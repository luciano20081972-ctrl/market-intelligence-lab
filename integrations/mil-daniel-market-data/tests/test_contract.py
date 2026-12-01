from __future__ import annotations

import json
import os
import unittest
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from helpers import ROOT, clock, make_fixture
from jsonschema import Draft202012Validator, FormatChecker
from market_contract.consumer import (
    UnsuitableData,
    require_usable_bars,
    validated_export,
)
from market_contract.contract import ExportRequest, Issue, MarketExport, Status
from market_contract.mil_adapter import MilAction, MilBar


class TestContract(unittest.TestCase):
    def setUp(self):
        self.fixture = make_fixture()

    def test_stock_and_provenance(self):
        data = self.fixture.export()
        self.assertEqual(data.status, Status.VERIFIED)
        self.assertEqual(data.instrument.symbol, "AAPL")
        bar = data.observations[1].bar
        stored = self.fixture.rows[1].row
        self.assertEqual(bar.prices.close, Decimal("106"))
        self.assertEqual(bar.provenance.source_checksum, stored.checksum)
        self.assertEqual(bar.provenance.record_id, stored.id)
        self.assertEqual(bar.provenance.source_id, stored.data_source_id)
        self.assertEqual(bar.provenance.revision, 1)
        self.assertEqual(bar.provenance.provider, "synthetic")
        self.assertEqual(data.observations[1].session.open_time, clock("2026-07-07T13:30:00Z"))

    def test_missing_session_bar(self):
        partial = self.fixture.export(rows=self.fixture.rows[:1])
        self.assertEqual(partial.status, Status.DEGRADED)
        missing = partial.observations[1]
        self.assertEqual(missing.status, Status.UNAVAILABLE)
        self.assertEqual(missing.issues, [Issue.MISSING])
        self.assertIsNone(missing.bar)
        self.assertEqual(self.fixture.export(rows=[]).status, Status.UNAVAILABLE)

    def test_closed_calendar_has_explicit_no_sessions_state(self):
        req = self.fixture.request.model_copy(
            update={
                "start_session": clock("2026-07-04T00:00:00Z").date(),
                "end_session": clock("2026-07-05T00:00:00Z").date(),
            }
        )
        data = self.fixture.export(request=req, sessions=[], rows=[])
        self.assertEqual(data.status, Status.UNAVAILABLE)
        self.assertEqual(data.issues, [Issue.NO_SESSIONS])

    def test_unconfirmed_calendar_or_conflict_scan(self):
        for option, issue in [
            ("calendar_complete", Issue.CALENDAR),
            ("conflict_scan_complete", Issue.CONFLICT_COVERAGE),
        ]:
            with self.subTest(option=option):
                data = self.fixture.export(**{option: False})
                self.assertEqual(data.status, Status.UNKNOWN)
                self.assertIn(issue, data.issues)

    def test_stale_and_boundary(self):
        req = self.fixture.request.model_copy(update={"max_retrieval_age_seconds": 540})
        data = self.fixture.export(request=req)
        self.assertEqual(data.status, Status.STALE)
        self.assertEqual(data.observations[0].issues, [Issue.STALE])
        self.assertEqual(data.observations[1].status, Status.VERIFIED)

    def test_duplicate(self):
        rows = [*self.fixture.rows, self.fixture.rows[0]]
        data = self.fixture.export(rows=rows)
        self.assertEqual(data.status, Status.DEGRADED)
        self.assertEqual(data.observations[0].issues, [Issue.DUPLICATE])
        self.assertIsNone(data.observations[0].bar)

    def test_known_or_observed_conflict(self):
        item = self.fixture.rows[0]
        provider = SimpleNamespace(
            id=UUID(int=9),
            code="fixture_shadow",
            adapter_type="synthetic",
        )
        conflicting = SimpleNamespace(
            **(
                vars(item.row)
                | {
                    "provider_id": provider.id,
                    "id": UUID(int=10),
                    "volume": item.row.volume + 1,
                }
            )
        )
        day = self.fixture.windows[0].session_date
        for option in [
            {"rows": [*self.fixture.rows, MilBar(conflicting, provider, item.source)]},
            {"unresolved_conflict_sessions": frozenset({day})},
        ]:
            with self.subTest(option=tuple(option)):
                data = self.fixture.export(**option)
                self.assertEqual(data.observations[0].issues, [Issue.CONFLICT])
                self.assertIsNone(data.observations[0].bar)

    def test_matching_secondary_provider_does_not_conflict(self):
        item = self.fixture.rows[0]
        provider = SimpleNamespace(
            id=UUID(int=9),
            code="fixture_shadow",
            adapter_type="synthetic",
        )
        matching = SimpleNamespace(
            **(
                vars(item.row)
                | {
                    "provider_id": provider.id,
                    "id": UUID(int=10),
                }
            )
        )
        data = self.fixture.export(
            rows=[*self.fixture.rows, MilBar(matching, provider, item.source)]
        )
        self.assertEqual(data.status, Status.VERIFIED)

    def test_invalid_values(self):
        for key, value in [
            ("open", Decimal("NaN")),
            ("close", Decimal("Infinity")),
            ("high", Decimal("95")),
            ("low", Decimal("-1")),
            ("adjusted_close", Decimal("-1")),
            ("volume", -5),
            ("volume", False),
            ("volume", "100"),
        ]:
            with self.subTest(key=key, value=value):
                f = make_fixture()
                setattr(f.rows[0].row, key, value)
                export = f.export()
                self.assertEqual(export.observations[0].issues, [Issue.NUMERIC])
                self.assertIsNone(export.observations[0].bar)

    def test_ambiguous_adjustments(self):
        f = self.fixture
        f.rows[0].row.adjustment_status = "provider_adjusted"
        f.rows[1].row.adjusted_close = Decimal("104")
        data = f.export()
        self.assertEqual(data.status, Status.DEGRADED)
        self.assertTrue(all(entry.issues == [Issue.ADJUSTMENT] for entry in data.observations))

    def test_unsupported_instrument(self):
        self.fixture.asset.asset_type = "ETF"
        data = self.fixture.export()
        self.assertEqual(data.status, Status.UNAVAILABLE)
        self.assertEqual(data.issues, [Issue.INSTRUMENT])
        self.assertEqual(data.observations, [])

    def test_provider_failures_redact_details(self):
        class Failure:
            classification = "rate_limited"

            def __str__(self):
                return "REDACTION_SENTINEL"

        data = self.fixture.export(provider_error=Failure())
        self.assertEqual(data.status, Status.UNAVAILABLE)
        self.assertEqual(data.issues, [Issue.RATE_LIMIT])
        self.assertNotIn("REDACTION_SENTINEL", data.model_dump_json())
        self.assertTrue(all(entry.bar is None for entry in data.observations))

    def test_invalid_or_future_timestamps(self):
        for field, value, expected in [
            ("event_time", clock("2026-07-06T20:00:00"), Issue.TIMESTAMP),
            ("event_time", clock("2026-07-06T19:59:00Z"), Issue.TIMESTAMP),
            ("publication_time", clock("2026-07-06T19:59:00Z"), Issue.TIMESTAMP),
            ("retrieval_time", clock("2026-07-06T20:01:00Z"), Issue.TIMESTAMP),
            ("retrieval_time", clock("2026-07-08T20:01:00Z"), Issue.AFTER_AS_OF),
        ]:
            with self.subTest(field=field, value=value):
                f = make_fixture()
                setattr(f.rows[0].row, field, value)
                export = f.export()
                all_issues = export.issues + export.observations[0].issues
                self.assertIn(expected, all_issues)
                self.assertIsNone(export.observations[0].bar)

    def test_request_and_rows_normalize_offsets(self):
        f = self.fixture
        req = ExportRequest.model_validate(
            f.request.model_dump()
            | {
                "as_of": "2026-07-07T16:15:00-04:00",
            }
        )
        f.rows[0].row.event_time = clock("2026-07-06T16:00:00-04:00")
        self.assertEqual(req.as_of, f.request.as_of)
        self.assertEqual(f.export(request=req).status, Status.VERIFIED)

    def test_missing_checksum_or_provider_binding_is_unknown(self):
        for name, value in [("checksum", ""), ("provider_id", UUID(int=99))]:
            with self.subTest(name=name):
                f = make_fixture()
                setattr(f.rows[0].row, name, value)
                data = f.export()
                self.assertEqual(data.status, Status.UNKNOWN)
                self.assertEqual(data.observations[0].issues, [Issue.PROVENANCE])

    def test_no_real_fallback(self):
        f = self.fixture
        req = ExportRequest.model_validate(
            f.request.model_dump() | {"dataset": "REAL", "provider": "fixture_real_shape"}
        )
        data = f.export(request=req, approved_providers=frozenset({"fixture_real_shape"}))
        self.assertEqual(data.status, Status.UNAVAILABLE)
        self.assertTrue(all(entry.bar is None for entry in data.observations))

    def test_legacy_synthetic_import_cannot_claim_real_by_flag_alone(self):
        f = self.fixture
        for item in f.rows:
            item.row.is_demonstration_data = False
        req = ExportRequest.model_validate(
            f.request.model_dump() | {"dataset": "REAL", "provider": "fixture_real_shape"}
        )
        data = f.export(request=req, approved_providers=frozenset({"fixture_real_shape"}))
        self.assertEqual(data.status, Status.UNAVAILABLE)

    def test_open_session_has_no_observation_prices(self):
        f = self.fixture
        req = ExportRequest.model_validate(
            f.request.model_dump()
            | {
                "as_of": "2026-07-07T19:59:00Z",
            }
        )
        data = f.export(request=req)
        self.assertEqual(data.observations[1].issues, [Issue.SESSION_OPEN])
        self.assertIsNone(data.observations[1].bar)

    def test_row_bound_never_returns_verified_partial_export(self):
        data = self.fixture.export(rows=[self.fixture.rows[0]] * 4097)
        self.assertEqual(data.status, Status.DEGRADED)
        self.assertIn(Issue.LIMIT, data.issues)
        self.assertTrue(all(entry.bar is None for entry in data.observations))

    def test_real_shape_requires_explicit_mil_source_mapping(self):
        f = self.fixture
        f.provider.code = "fixture_real_shape"
        f.provider.adapter_type = "fixture"
        f.source.provider_type = "historical-market-data"
        f.source.name = "provider:fixture_real_shape"
        f.source.id = UUID(int=513)
        for row in f.rows:
            row.row.is_demonstration_data = False
            row.row.data_source_id = f.source.id
        req = ExportRequest.model_validate(
            f.request.model_dump()
            | {
                "dataset": "REAL",
                "provider": "fixture_real_shape",
            }
        )
        allowed = frozenset({"fixture_real_shape"})
        self.assertEqual(f.export(request=req, approved_providers=allowed).status, Status.VERIFIED)
        f.source.name = "incorrect source binding"
        self.assertEqual(f.export(request=req, approved_providers=allowed).status, Status.UNKNOWN)

    def test_corporate_action_metadata_is_optional_as_of_and_unadjusted(self):
        f = self.fixture
        action = SimpleNamespace(
            id=UUID(int=11),
            provider_id=f.provider.id,
            asset_id=f.asset.id,
            status="active",
            action_type="split",
            original_symbol="AAPL",
            effective_time=f.sessions[0].open_time,
            publication_time=f.sessions[0].open_time,
            retrieval_time=f.sessions[0].close_time,
            checksum="0" * 64,
            record_version=2,
            ratio=Decimal(2),
            amount=None,
            currency=None,
            old_symbol=None,
            new_symbol=None,
        )
        future = SimpleNamespace(
            **(
                vars(action)
                | {
                    "id": UUID(int=12),
                    "retrieval_time": f.request.as_of + timedelta(seconds=1),
                }
            )
        )
        result = f.export(actions=[MilAction(action, f.provider), MilAction(future, f.provider)])
        self.assertEqual(len(result.corporate_actions), 1)
        self.assertEqual(result.corporate_actions[0].ratio, Decimal(2))
        self.assertEqual(result.corporate_action_coverage, "UNKNOWN")
        self.assertEqual(result.observations[0].bar.basis, "UNADJUSTED")

    def test_consumer_accepts_fixture_only_explicitly_and_requires_scope(self):
        f = self.fixture
        raw = f.export().model_dump_json().encode()
        options = {
            "expected_request": f.request,
            "expected_sessions": f.windows,
            "decision_time": f.request.as_of,
        }
        with self.assertRaisesRegex(UnsuitableData, "fixture mode"):
            require_usable_bars(raw, **options)
        self.assertEqual(len(require_usable_bars(raw, **options, allow_synthetic=True)), 2)
        with self.assertRaisesRegex(UnsuitableData, "calendar"):
            require_usable_bars(
                raw,
                **(options | {"expected_sessions": f.windows[:1]}),
                allow_synthetic=True,
            )
        different_session = f.windows[0].model_copy(
            update={"open_time": f.windows[0].open_time + timedelta(minutes=15)},
        )
        with self.assertRaisesRegex(UnsuitableData, "calendar"):
            require_usable_bars(
                raw,
                **(options | {"expected_sessions": [different_session, f.windows[1]]}),
                allow_synthetic=True,
            )
        with self.assertRaisesRegex(UnsuitableData, "decision time"):
            require_usable_bars(
                raw,
                **(options | {"decision_time": f.request.as_of + timedelta(seconds=1)}),
                allow_synthetic=True,
            )

    def test_consumer_rejects_malformed_or_misclassified_json(self):
        raw = self.fixture.export().model_dump_json()
        for tampered in [
            raw.replace('"schema_version":"1.0.0"', '"schema_version":"2.0.0"'),
            raw.replace('"schema_version":"1.0.0",', ""),
            raw.replace(
                '"schema_version":"1.0.0"', '"schema_version":"1.0.0","schema_version":"1.0.0"'
            ),
            raw.replace('"close":"106"', '"close":106'),
            raw.replace('"close":"106"', '"close":NaN'),
            raw.replace('"close":"106"', '"close":"0"'),
            raw.replace(',"basis":"UNADJUSTED"', ""),
            raw.replace(',"kind":"STOCK"', ""),
            raw.replace(',"corporate_action_coverage":"UNKNOWN"', ""),
            raw.replace('"max_retrieval_age_seconds":100000', '"max_retrieval_age_seconds":1'),
            raw.replace('"status":"VERIFIED"', '"status":"UNAVAILABLE"', 1),
            raw.replace('"symbol":"AAPL"', '"unexpected":1,"symbol":"AAPL"', 1),
            raw.replace('"2026-07-07T20:15:00Z"', "1783455300"),
            "{",
        ]:
            with self.subTest(tampered=tampered[:120]):
                with self.assertRaises(UnsuitableData):
                    validated_export(tampered.encode())
        with self.assertRaisesRegex(UnsuitableData, "size"):
            validated_export(b" " * (2 * 1024 * 1024 + 1))

    def test_published_schema_is_current_and_valid_fixtures_conform(self):
        schema = json.loads((ROOT / "schemas" / "market-export-v1.schema.json").read_bytes())
        expected = MarketExport.model_json_schema(mode="serialization")
        expected["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        self.assertEqual(schema, expected)
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        for path in sorted((ROOT / "fixtures").glob("valid-*.json")):
            with self.subTest(fixture=path.name):
                validator.validate(json.loads(path.read_bytes()))
                validated_export(path.read_bytes())
        for path in sorted((ROOT / "fixtures").glob("invalid-*.json")):
            with self.subTest(fixture=path.name):
                self.assertFalse(validator.is_valid(json.loads(path.read_bytes())))
                with self.assertRaises(UnsuitableData):
                    validated_export(path.read_bytes())

    @unittest.skipUnless(os.environ.get("MIL_BASELINE_ROOT"), "MIL baseline snapshot not supplied")
    def test_uses_mil_models_and_provider_error(self):
        from market_contract.contract import MIL_DEMO_SOURCE_ID

        from packages.database import models
        from packages.market_data.seed import DEMO_SOURCE_ID
        from packages.market_data.types import ProviderNetworkError

        self.assertEqual(MIL_DEMO_SOURCE_ID, DEMO_SOURCE_ID)

        self.assertTrue(
            Path(models.__file__).resolve().is_relative_to(Path(os.environ["MIL_BASELINE_ROOT"])),
        )
        fixture = make_fixture(models)
        self.assertEqual(fixture.export().status, Status.VERIFIED)
        failed = fixture.export(provider_error=ProviderNetworkError("DO_NOT_EXPORT"))
        self.assertEqual(failed.issues, [Issue.NETWORK])
        self.assertNotIn("DO_NOT_EXPORT", failed.model_dump_json())


if __name__ == "__main__":
    unittest.main()
