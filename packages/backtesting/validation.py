from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from packages.database.models import (
    BacktestRun,
    BacktestTrade,
    BacktestValidationReport,
    PriceBar,
    Signal,
)
from packages.market_data.calendars import xnys_daily_bar_open


def _rule(name: str, status: str, critical: bool, message: str) -> dict[str, object]:
    return {"name": name, "status": status, "critical": critical, "message": message}


def create_validation_report(session: Session, run: BacktestRun) -> BacktestValidationReport:
    trades = session.scalars(
        select(BacktestTrade).where(BacktestTrade.backtest_run_id == run.id)
    ).all()
    bars = session.scalars(
        select(PriceBar).where(PriceBar.id.in_([trade.source_price_bar_id for trade in trades]))
    ).all()
    by_id = {bar.id: bar for bar in bars}
    invalid_execution = any(
        trade.execution_time <= trade.signal_time
        or trade.source_price_bar_id not in by_id
        or trade.execution_time
        != xnys_daily_bar_open(by_id[trade.source_price_bar_id].event_time)
        for trade in trades
    )
    signal_marks = session.execute(
        select(Signal, PriceBar)
        .join(PriceBar, Signal.source_price_bar_id == PriceBar.id)
        .where(Signal.backtest_run_id == run.id)
    )
    publication_leak = any(
        min(signal.generated_at, signal.eligible_after)
        < max(bar.event_time, bar.publication_time, bar.effective_time)
        for signal, bar in signal_marks
    )
    stale = any(
        bar.retrieval_time > bar.event_time + timedelta(days=30)
        for bar in bars
        if not bar.is_demonstration_data
    )
    mixed_adjustment = len(set(run.adjustment_statuses)) > 1
    rules = [
        _rule(
            "look_ahead_bias",
            "failed" if invalid_execution or publication_leak else "passed",
            True,
            "Signal clock and execution-open boundaries checked.",
        ),
        _rule(
            "same_bar_execution",
            "failed" if invalid_execution else "passed",
            True,
            "Execution must use the modeled session open after the signal.",
        ),
        _rule(
            "publication_time_leakage",
            "failed" if publication_leak else "passed",
            True,
            "Signal eligibility checked against its source bar timestamps.",
        ),
        _rule(
            "revision_leakage",
            "not_evaluated",
            False,
            "Point-in-time revision sets are unavailable.",
        ),
        _rule(
            "corporate_action_leakage",
            "not_evaluated",
            False,
            "Point-in-time action versions are unavailable.",
        ),
        _rule(
            "mixed_adjustment_state",
            "failed" if mixed_adjustment else "passed",
            True,
            "Adjustment states checked.",
        ),
        _rule("training_test_overlap", "not_evaluated", False, "No training split is defined."),
        _rule(
            "feature_target_overlap", "not_evaluated", False, "No learned feature set is defined."
        ),
        _rule(
            "timezone_boundary",
            "passed" if all(t.execution_time.tzinfo for t in trades) else "failed",
            True,
            "Trade timestamps checked.",
        ),
        _rule(
            "missing_sessions",
            "warning" if run.execution_assumptions.get("coverage_warnings") else "passed",
            False,
            "Coverage warnings checked.",
        ),
        _rule(
            "stale_data", "warning" if stale else "passed", False, "Retrieval freshness checked."
        ),
        _rule(
            "survivorship_bias",
            "warning",
            False,
            "Point-in-time universe and delisting coverage are not available.",
        ),
    ]
    critical_failed = any(rule["critical"] and rule["status"] == "failed" for rule in rules)
    overall = (
        "failed"
        if critical_failed
        else "warning"
        if any(rule["status"] in {"warning", "not_evaluated"} for rule in rules)
        else "passed"
    )
    report = BacktestValidationReport(
        backtest_run_id=run.id,
        overall_status=overall,
        is_validated=not critical_failed,
        rules=rules,
    )
    session.add(report)
    return report
