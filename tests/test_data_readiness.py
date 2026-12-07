"""Offline qualification with synthetic payloads and disposable databases."""

import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from apps.api.routers import operations
from packages.database.models import LEGACY_WORKSPACE_ID, Asset, AssetListing, Provider
from packages.market_data.adapters import StooqAdapter
from packages.market_data.comparison import compare_providers
from packages.market_data.reference_sources import (
    NasdaqReferenceAdapter,
    SecCompanyTickerAdapter,
    reconcile_reference_records,
)
from packages.market_data.registry import ProviderRegistry
from packages.market_data.types import ProviderRateLimitError, ProviderSchemaError
from packages.world_data.manifests import sha256_bytes
from packages.world_data.providers import (
    OfficialJsonClient,
    SecDirectAdapter,
    parse_eia_electricity,
    parse_fred_observations,
)
from packages.world_data.temporal import QualityFlag

NOW = datetime(2026, 1, 10, 12, tzinfo=UTC)
NASDAQ_HEADER = b"Symbol|Security Name|Test Issue|ETF\n"
NASDAQ_ROW = b"MILDEMO|Synthetic Company|N|N\n"


@pytest.mark.parametrize("body", [b"{}", b'{"observations":null}', b'{"observations":[null]}'])
def test_fred_malformed_response_is_distinct_from_empty_observations(body: bytes) -> None:
    with pytest.raises(ProviderSchemaError):
        parse_fred_observations(body, NOW, vintage=False)
    assert parse_fred_observations(b'{"observations":[]}', NOW, vintage=False) == []


def test_fred_missing_nonfinite_and_zero_remain_distinct() -> None:
    body = json.dumps(
        {
            "observations": [
                {"date": "2026-01-01", "value": "."},
                {"date": "2026-01-02", "value": "NaN"},
                {"date": "2026-01-03", "value": "Infinity"},
                {"date": "2026-01-04", "value": "0"},
            ]
        }
    ).encode()
    missing, nan, infinity, zero = parse_fred_observations(body, NOW, vintage=False)
    assert (missing["value"], missing["truth"].quality_flags) == (None, (QualityFlag.MISSING,))
    for row in (nan, infinity):
        assert (row["value"], row["truth"].quality_flags) == (None, (QualityFlag.MALFORMED,))
    assert zero["value"] == 0 and zero["truth"].quality_flags == ()


def test_alfred_exact_duplicate_is_idempotent_and_conflicting_vintage_is_rejected() -> None:
    first = {"date": "2026-01-01", "realtime_start": "2026-01-03", "value": "1"}

    def encode(*rows: dict[str, str]) -> bytes:
        return json.dumps({"observations": rows}).encode()

    assert len(parse_fred_observations(encode(first, first), NOW, vintage=True)) == 1
    with pytest.raises(ProviderSchemaError, match="conflicting"):
        parse_fred_observations(encode(first, {**first, "value": "2"}), NOW, vintage=True)
    with pytest.raises(ProviderSchemaError, match="date"):
        parse_fred_observations(encode({"date": "2026-01-01", "value": "1"}), NOW, vintage=True)


@pytest.mark.parametrize("accepted", [[], ["2026-01-02T12:00:00"]])
def test_sec_rejects_misaligned_columns_and_naive_acceptance(accepted: list[str]) -> None:
    body = json.dumps(
        {
            "cik": 1234567890,
            "filings": {
                "recent": {
                    "accessionNumber": ["1234567890-26-000001"],
                    "form": ["10-K"],
                    "filingDate": ["2026-01-02"],
                    "acceptanceDateTime": accepted,
                }
            },
        }
    ).encode()
    with pytest.raises(ProviderSchemaError):
        SecDirectAdapter.parse_submissions(body, NOW)


@pytest.mark.parametrize(
    "header", ["120", format_datetime(NOW + timedelta(seconds=120), usegmt=True)]
)
def test_official_and_reference_adapters_surface_rate_limits_without_retries(
    header: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("packages.market_data.rate_limit.utc_now", lambda: NOW)
    requests: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.host)
        return httpx.Response(429, headers={"Retry-After": header})

    transport = httpx.MockTransport(handle)
    sec = SecDirectAdapter(
        OfficialJsonClient("MIL fixture contact@example.invalid", transport=transport)
    )
    nasdaq = NasdaqReferenceAdapter(transport=transport)
    for call in (lambda: sec.submissions(1234567890), nasdaq.fetch):
        with pytest.raises(ProviderRateLimitError) as captured:
            call()
        assert captured.value.retry_after_seconds == 120
    assert requests == ["data.sec.gov", "www.nasdaqtrader.com"]


def test_reference_snapshot_duplication_and_missing_listing_do_not_claim_delisting(
    engine: Engine,
) -> None:
    first = NasdaqReferenceAdapter.parse("nasdaq", NASDAQ_HEADER + NASDAQ_ROW * 2)
    assert len(first) == 1
    with pytest.raises(ProviderSchemaError, match="conflicting"):
        NasdaqReferenceAdapter.parse(
            "nasdaq", NASDAQ_HEADER + NASDAQ_ROW + b"MILDEMO|Different Synthetic Company|N|N\n"
        )
    replacement = NasdaqReferenceAdapter.parse(
        "nasdaq", NASDAQ_HEADER + b"MILALT|Other Synthetic Company|N|N\n"
    )
    with Session(engine) as session:
        reconcile_reference_records(session, first, retrieved_at=NOW)
        reconcile_reference_records(session, replacement, retrieved_at=NOW + timedelta(days=1))
        listing = session.scalar(select(AssetListing).where(AssetListing.symbol == "MILDEMO"))
        assert listing is not None and listing.listing_status == "INACTIVE"
        assert listing.provenance["status_basis"] == "absent_from_reference_snapshot"


def test_empty_sec_ticker_snapshot_is_a_failure() -> None:
    with pytest.raises(ProviderSchemaError, match="no security records"):
        SecCompanyTickerAdapter.parse(b'{"fields":["cik","name","ticker","exchange"],"data":[]}')


def test_a_window_without_bars_cannot_establish_agreement(engine: Engine) -> None:
    with Session(engine) as session:
        asset = session.scalar(select(Asset).where(Asset.symbol == "AAPL"))
        primary = session.scalar(select(Provider).where(Provider.code == "massive"))
        secondary = session.scalar(select(Provider).where(Provider.code == "alpaca"))
        assert asset is not None and primary is not None and secondary is not None
        result = compare_providers(
            session,
            workspace_id=LEGACY_WORKSPACE_ID,
            asset=asset,
            primary_provider_id=primary.id,
            secondary_provider_id=secondary.id,
            start_time=NOW - timedelta(days=2),
            end_time=NOW,
        )
        assert result.resolution_status == "insufficient_data"
        assert result.summary["session_coverage_agreement"] is None


def test_eia_requires_the_reported_geography_and_units() -> None:
    row = {"period": "2026-01", "price": "0"}
    body = json.dumps({"response": {"data": [row]}}).encode()
    with pytest.raises(ProviderSchemaError, match="geography or units"):
        parse_eia_electricity(body, NOW)
    row.update({"stateid": "US", "price-units": "cents/kWh"})
    body = json.dumps({"response": {"data": [row]}}).encode()
    assert parse_eia_electricity(body, NOW)[0]["value"] == 0


def test_sec_payload_preserves_checksum_without_recording_query_secrets() -> None:
    body = b'{"filings":{"recent":{}}}'

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.params["fixture"] == "discarded"
        return httpx.Response(200, content=body)

    client = OfficialJsonClient(
        "MIL fixture contact@example.invalid", transport=httpx.MockTransport(handle)
    )
    payload = client.get("https://data.sec.gov/submissions/fixture.json", {"fixture": "discarded"})
    assert payload.source_url == "https://data.sec.gov/submissions/fixture.json"
    assert payload.checksum == sha256_bytes(body)


@pytest.mark.parametrize("body", [b"<html>unavailable</html>", b"{broken", b"[]"])
def test_official_transport_rejects_malformed_success_responses(body: bytes) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=body))
    client = OfficialJsonClient("MIL fixture contact@example.invalid", transport=transport)
    with pytest.raises(ProviderSchemaError):
        client.get("https://data.sec.gov/submissions/fixture.json")


def test_truncated_reference_row_is_not_an_accepted_snapshot() -> None:
    with pytest.raises(ProviderSchemaError, match="malformed security row"):
        NasdaqReferenceAdapter.parse(
            "nasdaq", NASDAQ_HEADER + NASDAQ_ROW + b"TRUNCATED|Only name\n"
        )


def test_rate_limited_provider_probe_preserves_evidence_without_claiming_no_data(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class ThrottledStooq(StooqAdapter):
        def test_connectivity(self) -> dict[str, object]:
            raise ProviderRateLimitError(
                "Provider asked the fixture to wait", retry_after_seconds=30
            )

    registry = ProviderRegistry()
    registry.register(
        ThrottledStooq(
            transport=httpx.MockTransport(
                lambda _: pytest.fail("offline fixture must not call the provider")
            )
        )
    )
    monkeypatch.setattr(operations, "default_registry", registry)
    provider_id = next(
        row["id"]
        for row in client.get("/api/v1/providers?page_size=100").json()["items"]
        if row["code"] == "stooq"
    )
    response = client.post(f"/api/v1/providers/{provider_id}/test")
    assert response.status_code == 200
    assert response.json()["response_classification"] == "rate_limited"
    status = client.get(f"/api/v1/providers/{provider_id}/status").json()
    assert status["health"] == "degraded" and status["reachable"] is True
    assert status["response_classification"] == "rate_limited" and status["data_available"] is None
