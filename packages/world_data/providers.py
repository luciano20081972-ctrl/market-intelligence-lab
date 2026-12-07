from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from packages.market_data.rate_limit import retry_after_seconds
from packages.market_data.types import (
    ProviderAccessDeniedError,
    ProviderContentTypeError,
    ProviderHtmlResponseError,
    ProviderNetworkError,
    ProviderRateLimitError,
    ProviderResponseTooLargeError,
    ProviderSchemaError,
    ProviderTemporaryError,
)
from packages.world_data.manifests import sha256_bytes
from packages.world_data.temporal import QualityFlag, TemporalTruth


def normalize_cik(value: str | int) -> str:
    digits = str(value).strip().removeprefix("CIK").replace("-", "")
    if not digits.isdigit() or len(digits) > 10:
        raise ValueError("CIK must contain at most ten digits")
    return digits.zfill(10)


def normalize_accession(value: str) -> str:
    digits = value.replace("-", "").strip()
    if len(digits) != 18 or not digits.isdigit():
        raise ValueError("accession number must contain exactly eighteen digits")
    return f"{digits[:10]}-{digits[10:12]}-{digits[12:]}"


@dataclass(frozen=True)
class AcquiredPayload:
    body: bytes
    checksum: str
    retrieved_at: datetime
    source_url: str


def _json_object(payload: bytes) -> dict[str, Any]:
    try:
        root = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderSchemaError("Official source returned malformed JSON") from exc
    if not isinstance(root, dict):
        raise ProviderSchemaError("Official source did not return a JSON object")
    return root


def _observations(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ProviderSchemaError("Official source omitted a valid observations array")
    return value


class OfficialJsonClient:
    max_response_bytes = 8_000_000

    def __init__(
        self,
        user_agent: str,
        timeout: float = 20.0,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not 1 <= timeout <= 60:
            raise ValueError("Official source timeout must be between 1 and 60 seconds")
        self.user_agent = user_agent
        self.timeout = timeout
        self.transport = transport

    def get(self, url: str, params: dict[str, str] | None = None) -> AcquiredPayload:
        try:
            with (
                httpx.Client(
                    transport=self.transport,
                    timeout=self.timeout,
                    follow_redirects=False,
                    headers={"User-Agent": self.user_agent, "Accept": "application/json"},
                ) as client,
                client.stream("GET", url, params=params) as response,
            ):
                status = response.status_code
                if status == 429:
                    raise ProviderRateLimitError(
                        "Official source rate limit reached; retry later",
                        retry_after_seconds=retry_after_seconds(
                            response.headers.get("retry-after")
                        ),
                    )
                if status in {401, 403}:
                    raise ProviderAccessDeniedError("Official source denied the bounded request")
                if status >= 500:
                    raise ProviderTemporaryError("Official source is temporarily unavailable")
                if status != 200:
                    raise ProviderSchemaError("Official source returned an unexpected status")
                content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
                if content_type == "text/html":
                    raise ProviderHtmlResponseError("Official source returned an HTML access page")
                if content_type not in {"", "application/json", "text/json"}:
                    raise ProviderContentTypeError(
                        "Official source returned an unexpected media type"
                    )
                content = bytearray()
                for chunk in response.iter_bytes(chunk_size=65_536):
                    if len(content) + len(chunk) > self.max_response_bytes:
                        raise ProviderResponseTooLargeError(
                            "Official source response exceeded the size limit"
                        )
                    content.extend(chunk)
                body = bytes(content)
                source_url = str(response.url.copy_with(query=None))
        except httpx.RequestError as exc:
            raise ProviderNetworkError("Official source was unavailable") from exc
        _json_object(body)
        return AcquiredPayload(body, sha256_bytes(body), datetime.now(UTC), source_url)


class SecDirectAdapter:
    base_url = "https://data.sec.gov"

    def __init__(self, client: OfficialJsonClient) -> None:
        self.client = client

    def submissions(self, cik: str | int) -> AcquiredPayload:
        return self.client.get(f"{self.base_url}/submissions/CIK{normalize_cik(cik)}.json")

    def companyfacts(self, cik: str | int) -> AcquiredPayload:
        cik_value = normalize_cik(cik)
        return self.client.get(f"{self.base_url}/api/xbrl/companyfacts/CIK{cik_value}.json")

    @staticmethod
    def parse_submissions(payload: bytes, retrieved_at: datetime) -> list[dict[str, Any]]:
        source = _json_object(payload)
        filings = source.get("filings")
        recent = filings.get("recent") if isinstance(filings, dict) else None
        fields = ("accessionNumber", "form", "acceptanceDateTime", "filingDate")
        if not isinstance(recent, dict) or any(
            not isinstance(recent.get(field), list) for field in fields
        ):
            raise ProviderSchemaError("SEC submissions omitted required columns")
        if len({len(recent[field]) for field in fields}) != 1:
            raise ProviderSchemaError("SEC submission columns have inconsistent lengths")
        if retrieved_at.utcoffset() is None:
            raise ValueError("Retrieval timestamp must be timezone-aware")
        try:
            cik = normalize_cik(source["cik"])
        except (KeyError, ValueError) as exc:
            raise ProviderSchemaError("SEC submissions omitted a valid issuer identity") from exc

        rows: dict[str, dict[str, Any]] = {}
        for accession, form, accepted_text, filed in zip(
            *(recent[field] for field in fields), strict=True
        ):
            if not all(
                isinstance(item, str) and item.strip()
                for item in (accession, form, accepted_text, filed)
            ):
                raise ProviderSchemaError("SEC submissions contained a malformed filing row")
            try:
                key = normalize_accession(accession)
                accepted = datetime.fromisoformat(accepted_text)
                date.fromisoformat(filed)
            except ValueError as exc:
                raise ProviderSchemaError(
                    "SEC submissions contained an invalid identifier or date"
                ) from exc
            if accepted.utcoffset() is None:
                raise ProviderSchemaError("SEC acceptance timestamp omitted its timezone")
            accepted = accepted.astimezone(UTC)
            row = {
                "cik": cik,
                "accession_number": key,
                "form": form,
                "is_amendment": form.endswith("/A"),
                "filed": filed,
                "accepted_at": accepted,
                "retrieval_time": retrieved_at,
                "simulation_eligible_time": max(accepted, retrieved_at),
            }
            if key in rows and rows[key] != row:
                raise ProviderSchemaError("SEC submissions contained conflicting accessions")
            rows[key] = row
        return list(rows.values())


def parse_decimal(value: str) -> tuple[Decimal | None, tuple[QualityFlag, ...]]:
    if value in {".", "", "NA", "null"}:
        return None, (QualityFlag.MISSING,)
    try:
        number = Decimal(value)
        if number.is_finite():
            return number, ()
    except InvalidOperation:
        pass
    return None, (QualityFlag.MALFORMED,)


def parse_fred_observations(
    payload: bytes, retrieved_at: datetime, vintage: bool
) -> list[dict[str, Any]]:
    source = _json_object(payload)
    parsed: dict[tuple[datetime, datetime], dict[str, Any]] = {}
    for row in _observations(source.get("observations")):
        realtime_end = row.get("realtime_end")
        try:
            observation_date = date.fromisoformat(row["date"])
            revision_text = (
                row["realtime_start"] if vintage else row.get("realtime_start", row["date"])
            )
            revision_date = date.fromisoformat(revision_text)
            if realtime_end is not None and date.fromisoformat(realtime_end) < revision_date:
                raise ValueError("realtime_end precedes realtime_start")
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderSchemaError("FRED observation had an invalid date or vintage") from exc
        observation = datetime.combine(observation_date, datetime.min.time(), UTC)
        revision = datetime.combine(revision_date, datetime.min.time(), UTC)
        raw_value = row.get("value")
        source_value = "." if raw_value is None else str(raw_value)
        value, flags = parse_decimal(source_value)
        publication = revision if vintage else retrieved_at
        truth = TemporalTruth(
            event_time=observation,
            observation_time=observation,
            publication_time=publication,
            retrieval_time=retrieved_at,
            effective_time=observation,
            revision_time=revision,
            simulation_eligible_time=max(publication, retrieved_at, revision),
            precision="day",
            quality_flags=flags + ((QualityFlag.REVISED,) if vintage else ()),
        )
        key = (observation, revision)
        result = {
            "value": value,
            "source_value": source_value,
            "truth": truth,
            "realtime_end": realtime_end,
        }
        if key in parsed and parsed[key] != result:
            raise ProviderSchemaError(
                "FRED response contained conflicting observations for one vintage"
            )
        parsed[key] = result
    return list(parsed.values())


def get_observation_as_of(rows: list[dict[str, Any]], as_of: datetime) -> dict[str, Any] | None:
    visible = [row for row in rows if row["truth"].visible_as_of(as_of)]
    return max(visible, key=lambda row: row["truth"].revision_time, default=None)


def parse_eia_electricity(payload: bytes, retrieved_at: datetime) -> list[dict[str, Any]]:
    source = _json_object(payload)
    response = source.get("response")
    rows: list[dict[str, Any]] = []
    for row in _observations(response.get("data") if isinstance(response, dict) else None):
        period = row.get("period")
        geography, units = row.get("stateid"), row.get("price-units")
        if not all(isinstance(item, str) and item.strip() for item in (geography, units)):
            raise ProviderSchemaError("EIA observation omitted its geography or units")
        try:
            if not isinstance(period, str) or len(period) != 7 or period[4] != "-":
                raise ValueError("invalid monthly period")
            observed = datetime.fromisoformat(f"{period}-01").replace(tzinfo=UTC)
        except ValueError as exc:
            raise ProviderSchemaError("EIA observation had an invalid monthly period") from exc
        raw_value = row.get("price", row.get("value"))
        source_value = "" if raw_value is None else str(raw_value)
        value, flags = parse_decimal(source_value)
        truth = TemporalTruth(
            event_time=observed,
            observation_time=observed,
            publication_time=retrieved_at,
            retrieval_time=retrieved_at,
            effective_time=observed,
            revision_time=retrieved_at,
            simulation_eligible_time=retrieved_at,
            precision="month",
            quality_flags=flags,
        )
        rows.append(
            {
                "value": value,
                "source_value": source_value,
                "geography": geography,
                "units": units,
                "truth": truth,
            }
        )
    return rows
