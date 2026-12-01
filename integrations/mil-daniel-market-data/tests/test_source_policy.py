"""Fixture-only regressions for dataset and provenance eligibility."""

from __future__ import annotations

import json
import unittest
from uuid import UUID

from helpers import ROOT, make_fixture
from market_contract.consumer import UnsuitableData, require_usable_bars, validated_export
from market_contract.contract import (
    BUNDLED_FIXTURE_SOURCE_ID,
    MIL_DEMO_SOURCE_ID,
    ExportRequest,
    MarketExport,
    Status,
)
from pydantic import ValidationError


class TestSourcePolicy(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture()
        self.synthetic = json.loads((ROOT / "fixtures/valid-verified-synthetic.json").read_bytes())
        self.source = UUID(int=519)
        # These are fixture-only identities for checking policy behavior.
        self.provider = "fixture_policy_provider"

    def real_shape(self, *, provider=None, source=None):
        body = json.loads(json.dumps(self.synthetic))
        provider = provider or self.provider
        source = source or self.source
        body["request"].update(dataset="REAL", provider=provider)
        for entry in body["observations"]:
            entry["bar"]["provenance"].update(provider=provider, source_id=str(source))
        return body

    def consume(self, body, request=None, **kwargs):
        if request is None:
            request = ExportRequest.model_validate(body["request"])
        return require_usable_bars(
            json.dumps(body).encode(),
            expected_request=request,
            expected_sessions=self.fixture.windows,
            decision_time=request.as_of,
            **kwargs,
        )

    def test_exact_relabel_regression_at_both_boundaries(self):
        self.synthetic["request"]["dataset"] = "REAL"
        with self.assertRaisesRegex(ValidationError, "reserved synthetic provider"):
            MarketExport.model_validate(self.synthetic)
        # Pydantic model_copy(update=...) bypasses request validation. It cannot bypass the reader.
        expected = self.fixture.request.model_copy(update={"dataset": "REAL"})
        with self.assertRaisesRegex(UnsuitableData, "malformed market export"):
            self.consume(self.synthetic, expected, allow_synthetic=False)

    def test_synthetic_provider_is_reserved_in_request_without_observations(self):
        with self.assertRaisesRegex(ValidationError, "reserved synthetic provider"):
            ExportRequest.model_validate(self.fixture.request.model_dump() | {"dataset": "REAL"})

    def test_reserved_source_ids_cannot_appear_under_a_real_provider(self):
        for source_id in (BUNDLED_FIXTURE_SOURCE_ID, MIL_DEMO_SOURCE_ID):
            with self.subTest(source_id=source_id):
                body = self.real_shape(source=source_id)
                with self.assertRaisesRegex(ValidationError, "reserved source"):
                    MarketExport.model_validate(body)
                with self.assertRaises(UnsuitableData):
                    self.consume(body, source_policy={source_id: (self.provider, "REAL")})

    def test_mismatched_bar_provider_rejected_by_wire_contract(self):
        body = self.real_shape()
        body["observations"][0]["bar"]["provenance"]["provider"] = "fixture_other"
        with self.assertRaisesRegex(ValidationError, "provenance provider"):
            MarketExport.model_validate(body)

    def test_matching_provider_with_wrong_source_rejected_by_consumer(self):
        body = self.real_shape(source=UUID(int=520))
        with self.assertRaisesRegex(UnsuitableData, "unapproved provider or source"):
            self.consume(body, source_policy={self.source: (self.provider, "REAL")})

    def test_unapproved_provider_rejected_even_with_an_approved_source_id(self):
        body = self.real_shape(provider="fixture_unapproved")
        with self.assertRaisesRegex(UnsuitableData, "unapproved provider or source"):
            self.consume(body, source_policy={self.source: (self.provider, "REAL")})

    def test_known_source_with_a_different_dataset_class_is_rejected(self):
        body = self.real_shape()
        with self.assertRaisesRegex(UnsuitableData, "unapproved provider or source"):
            self.consume(body, source_policy={self.source: (self.provider, "SYNTHETIC")})

    def test_missing_provenance_rejected(self):
        for field in ("provider", "source_id", "source_checksum"):
            with self.subTest(field=field):
                body = self.real_shape()
                del body["observations"][0]["bar"]["provenance"][field]
                with self.assertRaises(ValidationError):
                    MarketExport.model_validate(body)
                with self.assertRaises(UnsuitableData):
                    validated_export(json.dumps(body).encode())

    def test_invalid_dataset_classification_rejected(self):
        self.synthetic["request"]["dataset"] = "LIVE"
        with self.assertRaises(ValidationError):
            MarketExport.model_validate(self.synthetic)
        with self.assertRaises(UnsuitableData):
            validated_export(json.dumps(self.synthetic).encode())

    def test_verified_quality_and_checksum_do_not_qualify_an_unknown_source(self):
        body = self.real_shape()
        self.assertEqual(MarketExport.model_validate(body).status, Status.VERIFIED)
        with self.assertRaisesRegex(UnsuitableData, "unapproved provider or source"):
            self.consume(body)

    def test_authorized_policy_matches_all_bars_with_fixture_real_shape(self):
        body = self.real_shape()
        policy = {self.source: (self.provider, "REAL")}
        self.assertEqual(len(self.consume(body, source_policy=policy)), 2)
        body["observations"][1]["bar"]["provenance"]["source_id"] = str(UUID(int=999))
        with self.assertRaisesRegex(UnsuitableData, "unapproved provider or source"):
            self.consume(body, source_policy=policy)

    def test_real_action_without_bound_source_rejected(self):
        body = self.real_shape()
        timestamp = body["observations"][0]["bar"]["event_time"]
        body["corporate_actions"].append(
            {
                "kind": "split",
                "effective_time": timestamp,
                "publication_time": timestamp,
                "retrieval_time": timestamp,
                "provenance": {
                    "provider": self.provider,
                    "reported_symbol": "AAPL",
                    "source_id": None,
                    "record_id": str(UUID(int=544)),
                    "revision": 1,
                    "source_checksum": "a" * 64,
                },
                "ratio": "2",
            }
        )
        self.assertEqual(MarketExport.model_validate(body).status, Status.VERIFIED)
        with self.assertRaisesRegex(UnsuitableData, "unapproved provider or source"):
            self.consume(body, source_policy={self.source: (self.provider, "REAL")})

    def test_every_non_verified_status_is_rejected_even_in_fixture_mode(self):
        for status in (Status.DEGRADED, Status.STALE, Status.UNAVAILABLE, Status.UNKNOWN):
            with self.subTest(status=status):
                path = ROOT / "fixtures" / f"valid-{status.lower()}.json"
                body = json.loads(path.read_bytes())
                self.assertEqual(MarketExport.model_validate(body).status, status)
                with self.assertRaisesRegex(UnsuitableData, f"export status is {status}"):
                    self.consume(body, allow_synthetic=True)

    def test_fixture_mode_requires_authorized_synthetic_source(self):
        self.assertEqual(len(self.consume(self.synthetic, allow_synthetic=True)), 2)
        self.synthetic["observations"][0]["bar"]["provenance"]["source_id"] = str(self.source)
        with self.assertRaisesRegex(UnsuitableData, "unapproved provider or source"):
            self.consume(self.synthetic, allow_synthetic=True)

    def test_production_mode_rejects_eligible_synthetic_observations(self):
        with self.assertRaisesRegex(UnsuitableData, "synthetic data requires fixture mode"):
            self.consume(self.synthetic, allow_synthetic=False)
