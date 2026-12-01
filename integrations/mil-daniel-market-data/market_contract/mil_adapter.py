"""Project pre-authorized MIL read-model rows into the versioned export."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import islice
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import TypeAdapter, ValidationError

from market_contract.contract import (
    MAX_ROWS,
    MAX_SESSIONS,
    VERSION,
    Bar,
    CorporateAction,
    ExportRequest,
    Instrument,
    Issue,
    MarketExport,
    Observation,
    Price,
    Prices,
    Provenance,
    SessionWindow,
    Stamp,
    classify,
    is_reserved_synthetic,
)

if TYPE_CHECKING:
    from packages.database.models import (
        Asset,
        DataSource,
        ExchangeCalendar,
        PriceBar,
        Provider,
        TradingSession,
    )
    from packages.database.models import (
        CorporateAction as MilCorporateAction,
    )
    from packages.market_data.types import ProviderError

parse_stamp = TypeAdapter(Stamp).validate_python
parse_price = TypeAdapter(Price).validate_python
PROVIDER_ISSUES = {
    "rate_limited": Issue.RATE_LIMIT,
    "network_unavailable": Issue.NETWORK,
    "access_denied": Issue.ACCESS,
    "no_data": Issue.MISSING,
    "unsupported_symbol": Issue.INSTRUMENT,
}


@dataclass(frozen=True)
class MilBar:
    row: PriceBar
    provider: Provider | None
    source: DataSource | None


@dataclass(frozen=True)
class MilAction:
    row: MilCorporateAction
    provider: Provider


def bounded[T](items: Iterable[T], maximum: int) -> list[T]:
    rows = list(islice(items, maximum + 1))
    if len(rows) > maximum:
        raise OverflowError("input exceeds the export limit")
    return rows


def clock_fields(row: PriceBar) -> dict[str, object]:
    return {
        "event_time": row.event_time,
        "publication_time": row.publication_time,
        "effective_time": row.effective_time,
        "retrieval_time": row.retrieval_time,
    }


def project_bar(
    item: MilBar,
    request: ExportRequest,
    approved: frozenset[str],
) -> tuple[Bar | None, Issue | None]:
    row, provider, source = item.row, item.provider, item.source
    if (
        provider is None
        or source is None
        or provider.id != row.provider_id
        or source.id != row.data_source_id
        or provider.code not in approved
    ):
        return None, Issue.PROVENANCE
    if request.dataset == "REAL" and (
        source.provider_type != "historical-market-data"
        or source.name != f"provider:{provider.code}"
    ):
        return None, Issue.PROVENANCE
    try:
        provenance = Provenance(
            provider=provider.code,
            reported_symbol=row.original_symbol,
            source_id=source.id,
            record_id=row.id,
            revision=row.record_version,
            source_checksum=row.checksum,
        )
    except ValidationError:
        return None, Issue.PROVENANCE
    try:
        prices = Prices(
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=row.volume,
        )
        adjusted_close = parse_price(row.adjusted_close)
    except ValidationError:
        return None, Issue.NUMERIC
    if row.adjustment_status != "unadjusted" or adjusted_close != prices.close:
        return None, Issue.ADJUSTMENT
    try:
        bar = Bar.model_validate(
            {**clock_fields(row), "prices": prices, "provenance": provenance, "basis": "UNADJUSTED"}
        )
    except ValidationError:
        return None, Issue.TIMESTAMP
    if bar.retrieval_time > request.as_of:
        return None, Issue.AFTER_AS_OF
    return bar, None


def synthetic_provider(provider: Provider) -> bool:
    return provider.code == "synthetic" or provider.adapter_type == "synthetic"


def synthetic(item: MilBar) -> bool:
    return bool(
        item.row.is_demonstration_data
        or is_reserved_synthetic(None, item.row.data_source_id)
        or item.provider
        and synthetic_provider(item.provider)
        or item.source
        and item.source.provider_type == "synthetic"
    )


def observation(
    window: SessionWindow,
    rows: list[MilBar],
    request: ExportRequest,
    approved: frozenset[str],
    failure: Issue | None,
    recorded_conflict: bool,
) -> Observation:
    bar = None
    issues: list[Issue] = []
    selected = [item for item in rows if item.provider and item.provider.code == request.provider]
    if failure:
        issues.append(failure)
    elif window.close_time > request.as_of:
        issues.append(Issue.SESSION_OPEN)
    elif recorded_conflict:
        issues.append(Issue.CONFLICT)
    elif len(selected) > 1:
        issues.append(Issue.DUPLICATE)
    elif not selected:
        missing_reason = (
            Issue.PROVENANCE if any(item.provider is None for item in rows) else Issue.MISSING
        )
        issues.append(missing_reason)
    else:
        bar, issue = project_bar(selected[0], request, approved)
        if issue:
            issues.append(issue)
        elif bar:
            for item in rows:
                if item is selected[0] or not item.provider or item.provider.code not in approved:
                    continue
                alternative, _ = project_bar(item, request, approved)
                if alternative and alternative.prices != bar.prices:
                    issues.append(Issue.CONFLICT)
                    bar = None
                    break
            if bar and request.as_of - bar.retrieval_time > timedelta(
                seconds=request.max_retrieval_age_seconds
            ):
                issues.append(Issue.STALE)
    return Observation(
        session=window,
        bar=bar,
        issues=issues,
        status=classify(issues, has_bar=bar is not None),
    )


def project_actions(
    actions: Iterable[MilAction],
    asset: Asset,
    request: ExportRequest,
    timezone: ZoneInfo,
) -> tuple[list[CorporateAction], set[Issue]]:
    result = []
    issues = set()
    known_ids = set()
    try:
        candidates = bounded(actions, MAX_SESSIONS)
    except OverflowError:
        return [], {Issue.LIMIT}
    for item in candidates:
        row, provider = item.row, item.provider
        if provider.code != request.provider or synthetic_provider(provider) != (
            request.dataset == "SYNTHETIC"
        ):
            continue
        if row.asset_id != asset.id or row.provider_id != provider.id:
            issues.add(Issue.SCOPE)
            continue
        if row.status != "active":
            issues.add(Issue.ACTION)
            continue
        try:
            effective = parse_stamp(row.effective_time)
            retrieval = parse_stamp(row.retrieval_time)
            if (
                not request.start_session
                <= effective.astimezone(timezone).date()
                <= request.end_session
                or max(effective, retrieval) > request.as_of
            ):
                continue
            action = CorporateAction.model_validate(
                {
                    "kind": row.action_type,
                    "effective_time": effective,
                    "publication_time": row.publication_time,
                    "retrieval_time": retrieval,
                    "provenance": {
                        "provider": provider.code,
                        "reported_symbol": row.original_symbol,
                        "source_id": None,
                        "record_id": row.id,
                        "revision": row.record_version,
                        "source_checksum": row.checksum,
                    },
                    "ratio": row.ratio,
                    "amount": row.amount,
                    "currency": row.currency,
                    "old_symbol": row.old_symbol,
                    "new_symbol": row.new_symbol,
                }
            )
            if row.id in known_ids:
                issues.add(Issue.ACTION)
                continue
            known_ids.add(row.id)
            result.append(action)
        except ValidationError:
            issues.add(Issue.ACTION)
    return sorted(result, key=lambda item: (item.effective_time, item.provenance.record_id)), issues


def export_market_data(
    request: ExportRequest,
    *,
    asset: Asset | None,
    calendar: ExchangeCalendar | None,
    sessions: Iterable[TradingSession],
    rows: Iterable[MilBar],
    calendar_complete: bool,
    approved_providers: frozenset[str],
    conflict_scan_complete: bool = False,
    unresolved_conflict_sessions: frozenset[date] = frozenset(),
    actions: Iterable[MilAction] = (),
    provider_error: ProviderError | None = None,
) -> MarketExport:
    """Export loaded rows only. The caller owns authorization and calendar completeness."""
    issues: set[Issue] = set()
    instrument = None
    zone = None
    windows: dict[date, SessionWindow] = {}
    actions_out: list[CorporateAction] = []
    observations: list[Observation] = []
    if asset is None or asset.asset_type.lower() not in {"stock", "equity"}:
        issues.add(Issue.INSTRUMENT)
    else:
        try:
            instrument = Instrument(
                instrument_id=asset.id,
                symbol=asset.symbol,
                exchange=asset.exchange,
                currency=asset.currency,
                kind="STOCK",
            )
            if instrument.symbol != request.symbol:
                instrument = None
                issues.add(Issue.SCOPE)
        except ValidationError:
            issues.add(Issue.INSTRUMENT)
    if calendar is not None and calendar.code == request.calendar:
        try:
            zone = ZoneInfo(calendar.timezone)
            for session in bounded(sessions, MAX_SESSIONS):
                if session.calendar_id != calendar.id or session.status != "open":
                    raise ValueError("unexpected calendar or session state")
                window = SessionWindow.model_validate(
                    {
                        "session_date": session.session_date,
                        "open_time": session.open_time,
                        "close_time": session.close_time,
                        "early_close": session.is_early_close,
                    }
                )
                day = window.session_date
                if (
                    day != window.close_time.astimezone(zone).date()
                    or not request.start_session <= day <= request.end_session
                    or day in windows
                ):
                    raise ValueError("invalid calendar coverage")
                windows[day] = window
        except (ValueError, OverflowError, ZoneInfoNotFoundError):
            windows.clear()
            zone = None
    confirmed = bool(zone and calendar_complete)
    if not confirmed:
        issues.add(Issue.CALENDAR)
    if not conflict_scan_complete:
        issues.add(Issue.CONFLICT_COVERAGE)
    if unresolved_conflict_sessions - windows.keys():
        issues.add(Issue.SCOPE)
    failure = None
    if provider_error is not None:
        failure = PROVIDER_ISSUES.get(provider_error.classification, Issue.PROVIDER)
        issues.add(failure)
    elif request.provider not in approved_providers:
        failure = Issue.PROVENANCE
        issues.add(failure)
    if instrument and zone and asset:
        if not windows:
            issues.add(Issue.NO_SESSIONS)
        grouped: dict[date, list[MilBar]] = defaultdict(list)
        if not failure:
            try:
                candidates = bounded(rows, MAX_ROWS)
            except OverflowError:
                candidates = []
                issues.add(Issue.LIMIT)
            for item in candidates:
                row = item.row
                if row.asset_id != asset.id or row.interval != request.interval:
                    issues.add(Issue.SCOPE)
                    continue
                if synthetic(item) != (request.dataset == "SYNTHETIC"):
                    continue
                try:
                    event = parse_stamp(row.event_time)
                except ValidationError:
                    issues.add(Issue.TIMESTAMP)
                    continue
                day = event.astimezone(zone).date()
                if day not in windows or event != windows[day].close_time:
                    issues.add(Issue.TIMESTAMP)
                    continue
                grouped[day].append(item)
            actions_out, action_issues = project_actions(actions, asset, request, zone)
            issues.update(action_issues)
        observations = [
            observation(
                windows[day],
                grouped[day],
                request,
                approved_providers,
                failure,
                recorded_conflict=day in unresolved_conflict_sessions,
            )
            for day in sorted(windows)
        ]
    all_issues = [*issues, *(issue for entry in observations for issue in entry.issues)]
    return MarketExport(
        schema_version=VERSION,
        request=request,
        instrument=instrument,
        status=classify(all_issues, has_bar=any(entry.bar is not None for entry in observations)),
        issues=sorted(issues),
        calendar_timezone=zone.key if zone else None,
        calendar_coverage="CONFIRMED" if confirmed else "UNKNOWN",
        conflict_scan_coverage="CONFIRMED" if conflict_scan_complete else "UNKNOWN",
        observations=observations,
        corporate_actions=actions_out,
        corporate_action_coverage="UNKNOWN",
    )
