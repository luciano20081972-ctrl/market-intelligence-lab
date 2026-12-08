from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from packages.backtesting.engine import BacktestEngine
from packages.backtesting.types import BacktestConfig, HistoricalBar
from packages.backtesting.validation import create_validation_report
from packages.database.models import BacktestRun, BacktestTrade, Signal


def _strategy_version(client: TestClient, strategy_type: str = "buy_and_hold") -> str:
    items = client.get("/api/v1/strategies").json()["items"]
    return next(
        item["latest_version"]["id"] for item in items if item["strategy_type"] == strategy_type
    )


def _payload(client: TestClient, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "strategy_version_id": _strategy_version(client),
        "symbols": ["AAPL", "MSFT"],
        "benchmark_symbol": "SPY",
        "start_time": "2025-01-02T21:00:00Z",
        "end_time": "2025-06-18T21:00:00Z",
        "initial_cash": "100000",
        "commission": "1",
        "spread_bps": "2",
        "slippage_bps": "1",
        "execution_delay": 1,
        "max_position_pct": "0.50",
        "max_total_exposure": "1.00",
    }
    payload.update(overrides)
    return payload


def test_backtest_shared_cash_metrics_and_provenance(client: TestClient) -> None:
    response = client.post("/api/v1/backtests", json=_payload(client))
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["is_hypothetical"] is True
    assert run["asset_symbols"] == ["AAPL", "MSFT"]
    assert Decimal(run["cash_balance"]) >= 0
    assert run["metrics"]["number_of_trades"] >= 2
    assert "benchmark_return" in run["metrics"]
    assert run["execution_assumptions"]["long_only"] is True
    assert run["data_source_identifiers"]
    curve = client.get(f"/api/v1/backtests/{run['id']}/equity-curve").json()
    assert len(curve) == 120
    assert max(Decimal(point["exposure"]) for point in curve) <= Decimal("1.000001")


def test_no_lookahead_and_delayed_execution(client: TestClient) -> None:
    first = client.post(
        "/api/v1/backtests", json=_payload(client, symbols=["AAPL"], execution_delay=1)
    ).json()
    second = client.post(
        "/api/v1/backtests", json=_payload(client, symbols=["AAPL"], execution_delay=2)
    ).json()
    trades_one = client.get(f"/api/v1/backtests/{first['id']}/trades").json()
    trades_two = client.get(f"/api/v1/backtests/{second['id']}/trades").json()
    assert trades_one and trades_two
    assert trades_one[0]["signal_time"] < trades_one[0]["execution_time"]
    assert trades_two[0]["execution_time"] > trades_one[0]["execution_time"]


def test_commission_spread_and_slippage_affect_results(client: TestClient) -> None:
    free = client.post(
        "/api/v1/backtests",
        json=_payload(client, symbols=["AAPL"], commission="0", spread_bps="0", slippage_bps="0"),
    ).json()
    costly = client.post(
        "/api/v1/backtests",
        json=_payload(
            client, symbols=["AAPL"], commission="10", spread_bps="20", slippage_bps="20"
        ),
    ).json()
    assert Decimal(costly["final_equity"]) < Decimal(free["final_equity"])
    costly_trades = client.get(f"/api/v1/backtests/{costly['id']}/trades").json()
    assert all(Decimal(trade["fees"]) == Decimal("10") for trade in costly_trades)


def test_position_and_total_exposure_limits(client: TestClient) -> None:
    run = client.post(
        "/api/v1/backtests",
        json=_payload(client, max_position_pct="0.10", max_total_exposure="0.15"),
    ).json()
    curve = client.get(f"/api/v1/backtests/{run['id']}/equity-curve").json()
    assert max(Decimal(point["exposure"]) for point in curve) <= Decimal("0.151")


def test_insufficient_shared_cash_is_safe(client: TestClient) -> None:
    response = client.post(
        "/api/v1/backtests",
        json=_payload(
            client,
            symbols=["AAPL"],
            initial_cash="10",
            commission="1000",
            max_position_pct="1",
        ),
    )
    assert response.status_code == 201
    assert Decimal(response.json()["cash_balance"]) == Decimal("10")
    assert response.json()["metrics"]["number_of_trades"] == 0


def test_backtest_validation_and_pagination(client: TestClient) -> None:
    invalid = client.post(
        "/api/v1/backtests", json=_payload(client, start_time="2025-02-01T00:00:00")
    )
    assert invalid.status_code == 422
    created = client.post("/api/v1/backtests", json=_payload(client)).json()
    listing = client.get("/api/v1/backtests?page=1&page_size=1").json()
    assert listing["total"] >= 1
    assert listing["items"][0]["id"] == created["id"]


def _daily_bars(*, delayed_index: int, published_at: datetime) -> list[HistoricalBar]:
    start = datetime(2026, 1, 5, 21, tzinfo=UTC)
    asset_id, source_id = uuid4(), uuid4()
    bars = []
    for index in range(5):
        event = start + timedelta(days=index)
        price = Decimal(100 + index)
        bars.append(
            HistoricalBar(
                id=uuid4(),
                asset_id=asset_id,
                data_source_id=source_id,
                symbol="AAPL",
                event_time=event,
                publication_time=published_at if index == delayed_index else event,
                effective_time=event,
                retrieval_time=published_at if index == delayed_index else event,
                open=price,
                high=price,
                low=price,
                close=price,
                volume=100,
            )
        )
    return bars


@pytest.mark.parametrize("publication_hour", [14, 16])
def test_late_publication_cannot_fill_at_an_earlier_session_open(publication_hour: int) -> None:
    # 14:30 UTC is the XNYS winter open. Equal timestamps are ineligible.
    release = datetime(
        2026, 1, 6, publication_hour, 30 if publication_hour == 14 else 0, tzinfo=UTC
    )
    bars = _daily_bars(delayed_index=0, published_at=release)
    result = BacktestEngine().run(
        bars_by_symbol={"AAPL": bars},
        benchmark_bars=bars,
        strategy_type="buy_and_hold",
        strategy_parameters={},
        config=BacktestConfig(symbols=["AAPL"]),
    )
    assert result.trades[0].execution_time == datetime(2026, 1, 7, 14, 30, tzinfo=UTC)
    assert result.trades[0].source_price_bar_id == bars[2].id


def test_lookback_signal_waits_for_delayed_input_to_be_published() -> None:
    release = datetime(2026, 1, 8, 16, tzinfo=UTC)
    bars = _daily_bars(delayed_index=0, published_at=release)
    result = BacktestEngine().run(
        bars_by_symbol={"AAPL": bars},
        benchmark_bars=bars,
        strategy_type="momentum",
        strategy_parameters={"lookback": 2},
        config=BacktestConfig(symbols=["AAPL"]),
    )
    assert result.signals[0].source_price_bar_id == bars[2].id
    assert result.signals[0].eligible_after == release
    assert result.trades[0].execution_time == datetime(2026, 1, 9, 14, 30, tzinfo=UTC)


def test_risk_rebalance_cannot_use_a_close_before_it_is_published() -> None:
    release = datetime(2026, 1, 8, 16, tzinfo=UTC)
    bars = _daily_bars(delayed_index=1, published_at=release)
    bars[1] = replace(bars[1], high=Decimal("200"), close=Decimal("200"))
    bars[2] = replace(bars[2], open=Decimal("150"), high=Decimal("150"), close=Decimal("101"))
    for index in (3, 4):
        bars[index] = replace(
            bars[index], open=Decimal("101"), low=Decimal("101"), close=Decimal("101")
        )
    result = BacktestEngine().run(
        bars_by_symbol={"AAPL": bars},
        benchmark_bars=bars,
        strategy_type="buy_and_hold",
        strategy_parameters={},
        config=BacktestConfig(symbols=["AAPL"]),
    )
    assert all(trade.execution_time.date() != bars[2].event_time.date() for trade in result.trades)
    assert result.trades[0].side == "buy"


@pytest.mark.parametrize(
    ("record", "rule"),
    [("trade", "same_bar_execution"), ("signal", "publication_time_leakage")],
)
def test_validation_detects_a_premature_trade_or_signal(
    client: TestClient, engine: Engine, record: str, rule: str
) -> None:
    response = client.post("/api/v1/backtests", json=_payload(client, symbols=["AAPL"]))
    assert response.status_code == 201
    run_id = UUID(response.json()["id"])
    with Session(engine) as session:
        run = session.get(BacktestRun, run_id)
        assert run is not None
        if record == "trade":
            fill = session.scalar(
                select(BacktestTrade).where(BacktestTrade.backtest_run_id == run_id)
            )
            assert fill is not None
            fill.execution_time = fill.signal_time
        else:
            signal = session.scalar(select(Signal).where(Signal.backtest_run_id == run_id))
            assert signal is not None
            signal.eligible_after -= timedelta(days=1)
        report = create_validation_report(session, run)
        outcomes = {item["name"]: item["status"] for item in report.rules}
        assert report.overall_status == "failed" and not report.is_validated
        assert outcomes[rule] == outcomes["look_ahead_bias"] == "failed"
