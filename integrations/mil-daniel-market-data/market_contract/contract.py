"""Version 1 wire contract and semantic validation, independent of MIL storage."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
    model_validator,
)

VERSION: Literal["1.0.0"] = "1.0.0"
MAX_SESSIONS = 366
MAX_ROWS = 4096
Dataset = Literal["REAL", "SYNTHETIC"]
SYNTHETIC_PROVIDER = "synthetic"
BUNDLED_FIXTURE_SOURCE_ID = UUID("00000000-0000-4000-8000-000000000004")
# MIL seed.DEMO_SOURCE_ID at the archived source baseline.
MIL_DEMO_SOURCE_ID = UUID("d2ab1b2f-34ce-5b31-8c69-85e706293c0e")
RESERVED_SYNTHETIC_SOURCES = frozenset({BUNDLED_FIXTURE_SOURCE_ID, MIL_DEMO_SOURCE_ID})


def is_reserved_synthetic(provider: str | None, source_id: UUID | None = None) -> bool:
    return provider == SYNTHETIC_PROVIDER or source_id in RESERVED_SYNTHETIC_SOURCES


TIMESTAMP = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$"
DAY = r"^\d{4}-\d{2}-\d{2}$"
DECIMAL = r"^(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?$"


def explicit_timestamp(value: object) -> object:
    if isinstance(value, datetime) or isinstance(value, str) and re.fullmatch(TIMESTAMP, value):
        return value
    raise ValueError("expected an offset-aware ISO 8601 timestamp")


def explicit_day(value: object) -> object:
    if type(value) is date or isinstance(value, str) and re.fullmatch(DAY, value):
        return value
    raise ValueError("expected an ISO calendar date")


def exact_decimal(value: object) -> Decimal:
    if isinstance(value, Decimal) and value.is_finite() and value.adjusted() in range(-8, 12):
        value = format(value, "f")
    if isinstance(value, str) and re.fullmatch(DECIMAL, value):
        return Decimal(value)
    raise ValueError("expected a finite decimal string with at most eight decimal places")


Stamp = Annotated[
    AwareDatetime,
    BeforeValidator(explicit_timestamp),
    AfterValidator(lambda t: t.astimezone(UTC)),
    WithJsonSchema({"type": "string", "format": "date-time", "pattern": TIMESTAMP}),
]
Day = Annotated[
    date,
    BeforeValidator(explicit_day),
    WithJsonSchema({"type": "string", "format": "date", "pattern": DAY}),
]
Price = Annotated[
    Decimal,
    BeforeValidator(exact_decimal),
    Field(gt=0),
    PlainSerializer(lambda amount: format(amount, "f"), return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": DECIMAL}),
]
Symbol = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9.\-]{0,15}$", strict=True)]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.\-]{0,47}$", strict=True)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$", strict=True)]
Checksum = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$", strict=True)]
ProviderSymbol = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9.^/_\-]{1,48}$", strict=True)
]


class Status(StrEnum):
    VERIFIED = "VERIFIED"
    DEGRADED = "DEGRADED"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"
    UNKNOWN = "UNKNOWN"


class Issue(StrEnum):
    MISSING = "missing_observation"
    NO_SESSIONS = "no_open_sessions"
    SESSION_OPEN = "session_not_closed"
    STALE = "stale_retrieval"
    DUPLICATE = "duplicate_observation"
    CONFLICT = "conflicting_sources"
    TIMESTAMP = "invalid_timestamp"
    AFTER_AS_OF = "after_as_of"
    NUMERIC = "invalid_price_or_volume"
    INSTRUMENT = "unsupported_instrument"
    PROVIDER = "provider_error"
    RATE_LIMIT = "rate_limited"
    NETWORK = "network_unavailable"
    ACCESS = "provider_access_denied"
    ADJUSTMENT = "adjustment_unverified"
    PROVENANCE = "provenance_unverified"
    CALENDAR = "calendar_unverified"
    CONFLICT_COVERAGE = "conflict_scan_unverified"
    SCOPE = "input_scope_mismatch"
    LIMIT = "input_limit_exceeded"
    ACTION = "corporate_action_unverified"


UNAVAILABLE = frozenset(
    {
        Issue.MISSING,
        Issue.NO_SESSIONS,
        Issue.SESSION_OPEN,
        Issue.AFTER_AS_OF,
        Issue.INSTRUMENT,
        Issue.PROVIDER,
        Issue.RATE_LIMIT,
        Issue.NETWORK,
        Issue.ACCESS,
    }
)
UNKNOWN = frozenset({Issue.PROVENANCE, Issue.CALENDAR, Issue.CONFLICT_COVERAGE})


def classify(issues: list[Issue], *, has_bar: bool) -> Status:
    codes = set(issues)
    if not codes:
        return Status.VERIFIED
    if codes - UNAVAILABLE - UNKNOWN - {Issue.STALE}:
        return Status.DEGRADED
    if codes & UNKNOWN:
        return Status.UNKNOWN
    if codes & UNAVAILABLE:
        return Status.DEGRADED if has_bar else Status.UNAVAILABLE
    return Status.STALE


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExportRequest(WireModel):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {"properties": {"dataset": {"const": "REAL"}}, "required": ["dataset"]},
            "then": {"properties": {"provider": {"not": {"const": SYNTHETIC_PROVIDER}}}},
        }
    )

    symbol: Symbol
    provider: Code
    dataset: Dataset
    calendar: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{4}$", strict=True)]
    start_session: Day
    end_session: Day
    as_of: Stamp
    max_retrieval_age_seconds: Annotated[int, Field(strict=True, ge=1, le=315576000)]
    interval: Literal["1d"] = "1d"

    @model_validator(mode="after")
    def verify_scope(self) -> Self:
        if self.dataset == "REAL" and is_reserved_synthetic(self.provider):
            raise ValueError("reserved synthetic provider is incompatible with REAL")
        if not 0 <= (self.end_session - self.start_session).days < MAX_SESSIONS:
            raise ValueError("expected an inclusive session window of at most 366 days")
        return self


class Instrument(WireModel):
    instrument_id: UUID
    symbol: Symbol
    exchange: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9 .\-]{1,32}$", strict=True)]
    currency: Currency
    kind: Literal["STOCK"]


class SessionWindow(WireModel):
    session_date: Day
    open_time: Stamp
    close_time: Stamp
    early_close: Annotated[bool, Field(strict=True)]

    @model_validator(mode="after")
    def valid_order(self) -> Self:
        if self.open_time >= self.close_time:
            raise ValueError("session open must precede close")
        return self


class Provenance(WireModel):
    provider: Code
    reported_symbol: ProviderSymbol
    source_id: UUID | None
    record_id: UUID
    revision: Annotated[int, Field(strict=True, ge=1)]
    source_checksum: Checksum

    def check_scope(self, request: ExportRequest) -> None:
        if self.provider != request.provider:
            raise ValueError("provenance provider differs from request")
        if self.source_id in RESERVED_SYNTHETIC_SOURCES and self.provider != SYNTHETIC_PROVIDER:
            raise ValueError("reserved source differs from its synthetic provider")
        if request.dataset == "REAL" and is_reserved_synthetic(self.provider, self.source_id):
            raise ValueError("reserved synthetic provenance is incompatible with REAL")


class Prices(WireModel):
    open: Price
    high: Price
    low: Price
    close: Price
    volume: Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]

    @model_validator(mode="after")
    def valid_ohlc(self) -> Self:
        if not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError("prices must satisfy the OHLC bounds")
        return self


class Bar(WireModel):
    event_time: Stamp
    publication_time: Stamp
    effective_time: Stamp
    retrieval_time: Stamp
    prices: Prices
    provenance: Provenance
    basis: Literal["UNADJUSTED"]

    @model_validator(mode="after")
    def valid_clock_order(self) -> Self:
        if self.provenance.source_id is None:
            raise ValueError("bar requires a source ID")
        if not (
            self.event_time <= self.publication_time <= self.retrieval_time
            and self.event_time <= self.effective_time <= self.retrieval_time
        ):
            raise ValueError("invalid event, publication, effective, or retrieval order")
        return self


class Observation(WireModel):
    session: SessionWindow
    status: Status
    issues: Annotated[list[Issue], Field(max_length=len(Issue))]
    bar: Bar | None

    @model_validator(mode="after")
    def status_matches_content(self) -> Self:
        if self.status != classify(self.issues, has_bar=self.bar is not None):
            raise ValueError("observation status does not match its issues")
        if (self.status in {Status.VERIFIED, Status.STALE}) != (self.bar is not None):
            raise ValueError("only verified or stale observations may contain prices")
        if self.bar and self.bar.event_time != self.session.close_time:
            raise ValueError("daily bar event time must be the exact session close")
        if len(self.issues) != len(set(self.issues)):
            raise ValueError("issue codes must be unique")
        return self


class CorporateAction(WireModel):
    kind: Literal["split", "reverse_split", "dividend", "symbol_change"]
    effective_time: Stamp
    publication_time: Stamp
    retrieval_time: Stamp
    provenance: Provenance
    ratio: Price | None = None
    amount: Price | None = None
    currency: Currency | None = None
    old_symbol: ProviderSymbol | None = None
    new_symbol: ProviderSymbol | None = None

    @model_validator(mode="after")
    def valid_metadata(self) -> Self:
        if self.publication_time > self.retrieval_time:
            raise ValueError("action retrieval precedes publication")
        if self.kind in {"split", "reverse_split"} and self.ratio is None:
            raise ValueError("split metadata requires a positive ratio")
        if self.kind == "dividend" and (self.amount is None or self.currency is None):
            raise ValueError("dividend metadata requires a positive amount and currency")
        if self.kind == "symbol_change" and (not self.old_symbol or not self.new_symbol):
            raise ValueError("symbol changes require both identifiers")
        return self


class MarketExport(WireModel):
    schema_version: Literal["1.0.0"]
    request: ExportRequest
    instrument: Instrument | None
    status: Status
    issues: Annotated[list[Issue], Field(max_length=len(Issue))]
    calendar_timezone: Annotated[str, StringConstraints(max_length=80)] | None
    calendar_coverage: Literal["CONFIRMED", "UNKNOWN"]
    conflict_scan_coverage: Literal["CONFIRMED", "UNKNOWN"]
    observations: Annotated[list[Observation], Field(max_length=MAX_SESSIONS)]
    corporate_actions: Annotated[list[CorporateAction], Field(max_length=MAX_SESSIONS)]
    corporate_action_coverage: Literal["UNKNOWN"]

    @model_validator(mode="after")
    def verify_response(self) -> Self:
        req = self.request
        if req.dataset == "REAL" and is_reserved_synthetic(req.provider):
            raise ValueError("reserved synthetic provider is incompatible with REAL")
        if self.instrument and self.instrument.symbol != req.symbol:
            raise ValueError("instrument does not match requested symbol")
        if len(self.issues) != len(set(self.issues)):
            raise ValueError("issue codes must be unique")
        zone = None
        if self.calendar_timezone is not None:
            try:
                zone = ZoneInfo(self.calendar_timezone)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("unknown calendar timezone") from None
        if self.calendar_coverage == "CONFIRMED" and zone is None:
            raise ValueError("confirmed calendar requires a timezone")
        if self.calendar_coverage == "UNKNOWN" and Issue.CALENDAR not in self.issues:
            raise ValueError("missing calendar coverage issue")
        if self.conflict_scan_coverage == "UNKNOWN" and Issue.CONFLICT_COVERAGE not in self.issues:
            raise ValueError("missing conflict coverage issue")
        if not self.observations and not self.issues:
            raise ValueError("empty response requires an issue")
        if (self.observations or self.corporate_actions) and not (zone and self.instrument):
            raise ValueError("observations and actions require timezone and instrument")
        all_issues = list(self.issues)
        dates = []
        records = set()
        has_bar = False
        ttl = timedelta(seconds=req.max_retrieval_age_seconds)
        for observation in self.observations:
            window = observation.session
            dates.append(window.session_date)
            if not req.start_session <= window.session_date <= req.end_session:
                raise ValueError("session outside request window")
            if zone and window.close_time.astimezone(zone).date() != window.session_date:
                raise ValueError("session label does not match market-local close date")
            all_issues.extend(observation.issues)
            bar = observation.bar
            if bar is None:
                continue
            has_bar = True
            bar.provenance.check_scope(req)
            if bar.retrieval_time > req.as_of:
                raise ValueError("bar knowledge time outside request")
            if bar.provenance.record_id in records:
                raise ValueError("bar record ID repeated")
            records.add(bar.provenance.record_id)
            stale = req.as_of - bar.retrieval_time > ttl
            if stale != (observation.status == Status.STALE):
                raise ValueError("bar freshness does not match reported status")
        if dates != sorted(set(dates)):
            raise ValueError("session dates must be sorted and unique")
        for action in self.corporate_actions:
            action.provenance.check_scope(req)
            if (
                not req.start_session
                <= action.effective_time.astimezone(zone).date()
                <= req.end_session
                or max(action.effective_time, action.retrieval_time) > req.as_of
            ):
                raise ValueError("corporate action outside session or knowledge window")
            if action.provenance.record_id in records:
                raise ValueError("record ID repeated")
            records.add(action.provenance.record_id)
        if self.status != classify(all_issues, has_bar=has_bar):
            raise ValueError("batch status does not match its issues")
        if self.status == Status.VERIFIED and (
            not self.instrument or self.calendar_coverage != "CONFIRMED"
        ):
            raise ValueError("verified batch requires instrument and confirmed calendar")
        return self
