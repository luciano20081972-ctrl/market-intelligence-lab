"""Read synthetic input and build either plain projections or actual MIL model rows."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from market_contract.contract import ExportRequest, SessionWindow
from market_contract.mil_adapter import MilBar, export_market_data

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "mil-input.json"


def fixture() -> dict:
    return json.loads(FIXTURE.read_bytes())


def clock(value: str) -> datetime:
    return datetime.fromisoformat(value)


@dataclass
class Fixture:
    request: ExportRequest
    asset: object
    calendar: object
    provider: object
    source: object
    sessions: list
    windows: list[SessionWindow]
    rows: list[MilBar]

    def export(self, **changes):
        arguments = {
            "request": self.request,
            "asset": self.asset,
            "calendar": self.calendar,
            "sessions": self.sessions,
            "rows": self.rows,
            "calendar_complete": True,
            "approved_providers": frozenset({"synthetic", "fixture_shadow"}),
            "conflict_scan_complete": True,
        }
        return export_market_data(**(arguments | changes))


def make_fixture(models=None) -> Fixture:
    data = fixture()

    def build(model_name, **attrs):
        factory = getattr(models, model_name) if models else SimpleNamespace
        return factory(**attrs)

    def identified(key, cls):
        attrs = data[key]
        return build(cls, **(attrs | {"id": UUID(attrs["id"])}))

    req = ExportRequest.model_validate(data["request"])
    asset = identified("asset", "Asset")
    calendar = identified("calendar", "ExchangeCalendar")
    provider = identified("provider", "Provider")
    source = identified("source", "DataSource")
    sessions = [
        build(
            "TradingSession",
            calendar_id=calendar.id,
            session_date=item["session_date"],
            open_time=clock(item["open_time"]),
            close_time=clock(item["close_time"]),
            status="open",
            is_early_close=item["early_close"],
        )
        for item in data["sessions"]
    ]
    rows = []
    for item in data["bars"]:
        fields = {
            key: clock(value)
            if key.endswith("_time")
            else Decimal(value)
            if key in {"open", "high", "low", "close", "adjusted_close"}
            else value
            for key, value in item.items()
        }
        fields["id"] = UUID(item["id"])
        bar = build(
            "PriceBar",
            **fields,
            asset_id=asset.id,
            data_source_id=source.id,
            provider_id=provider.id,
            interval="1d",
            is_demonstration_data=True,
            original_symbol=req.symbol,
            adjustment_status="unadjusted",
            record_version=1,
            checksum=sha256(json.dumps(item, sort_keys=True).encode()).hexdigest(),
        )
        rows.append(MilBar(bar, provider, source))
    windows = [SessionWindow.model_validate(item) for item in data["sessions"]]
    return Fixture(req, asset, calendar, provider, source, sessions, windows, rows)
