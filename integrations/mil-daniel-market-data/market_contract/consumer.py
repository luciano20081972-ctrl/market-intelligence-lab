"""Example Daniel policy for consuming the wire export without MIL imports."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import datetime
from types import MappingProxyType
from uuid import UUID

from market_contract.contract import (
    BUNDLED_FIXTURE_SOURCE_ID,
    SYNTHETIC_PROVIDER,
    Bar,
    Dataset,
    ExportRequest,
    MarketExport,
    SessionWindow,
    Status,
    is_reserved_synthetic,
)

MAX_EXPORT_BYTES = 2 * 1024 * 1024
SourcePolicy = Mapping[UUID, tuple[str, Dataset]]
FIXTURE_SOURCE_POLICY: SourcePolicy = MappingProxyType(
    {
        BUNDLED_FIXTURE_SOURCE_ID: (SYNTHETIC_PROVIDER, "SYNTHETIC"),
    }
)


class UnsuitableData(ValueError):
    """Safe rejection at the consumer boundary."""


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def reject_constant(_: str) -> None:
    raise ValueError("non-finite JSON constant")


def validated_export(payload: bytes) -> MarketExport:
    if len(payload) > MAX_EXPORT_BYTES:
        raise UnsuitableData("export exceeds the consumer size limit")
    try:
        body = json.loads(
            payload,
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )
        return MarketExport.model_validate(body)
    except (ValueError, RecursionError):
        raise UnsuitableData("malformed market export") from None


def require_usable_bars(
    payload: bytes,
    *,
    expected_request: ExportRequest,
    expected_sessions: Iterable[SessionWindow],
    decision_time: datetime,
    allow_synthetic: bool = False,
    source_policy: SourcePolicy = FIXTURE_SOURCE_POLICY,
) -> tuple[Bar, ...]:
    """Check a payload using caller-owned policy, after any transport authentication."""
    export = validated_export(payload)
    if export.request != expected_request:
        raise UnsuitableData("export does not match requested scope or freshness policy")
    if export.status != Status.VERIFIED:
        raise UnsuitableData(f"export status is {export.status}")
    if export.request.dataset == "SYNTHETIC" and not allow_synthetic:
        raise UnsuitableData("synthetic data requires fixture mode")
    if [entry.session for entry in export.observations] != sorted(
        expected_sessions, key=lambda window: window.session_date
    ):
        raise UnsuitableData("session coverage differs from expected calendar")
    if decision_time.tzinfo is None or decision_time.utcoffset() is None:
        raise UnsuitableData("decision time must include an offset")
    if decision_time != expected_request.as_of:
        raise UnsuitableData("evaluate the export at the requested decision time")
    bars = tuple(entry.bar for entry in export.observations if entry.bar is not None)
    provenances = [bar.provenance for bar in bars]
    provenances.extend(
        action.provenance
        for action in export.corporate_actions
        if expected_request.dataset == "REAL" or action.provenance.source_id is not None
    )
    for provenance in provenances:
        source = provenance.source_id
        if (
            source is None
            or provenance.provider != expected_request.provider
            or source_policy.get(source) != (expected_request.provider, expected_request.dataset)
            or expected_request.dataset == "REAL"
            and is_reserved_synthetic(provenance.provider, source)
        ):
            raise UnsuitableData("unapproved provider or source provenance")
    return bars
