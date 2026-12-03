import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api";
import { ReportTable } from "../components/ReportTable";
import { marketPrice, marketTime, metricText } from "../marketPresentation";
import { EmptyState, ErrorState, LoadingState } from "../components/States";

function Sparkline({ values, label, color = "var(--accent)" }: { values: number[]; label: string; color?: string }) {
  if (!values.length) return null;
  const low = Math.min(...values); const high = Math.max(...values); const span = high - low || 1;
  const points = values.map((value, index) => `${index / Math.max(values.length - 1, 1) * 1000},${180 - (value - low) / span * 160}`).join(" ");
  return <svg className="research-chart" viewBox="0 0 1000 200" role="img" aria-label={label}><polyline points={points} fill="none" stroke={color} strokeWidth="3" /></svg>;
}

export function BacktestDetail() {
  const { id = "" } = useParams();
  const [showObservations, setShowObservations] = useState(false);
  const run = useQuery({ queryKey: ["backtest", id], queryFn: () => api.backtest(id) });
  const trades = useQuery({ queryKey: ["backtest-trades", id], queryFn: () => api.backtestTrades(id) });
  const curve = useQuery({ queryKey: ["backtest-equity", id], queryFn: () => api.backtestEquity(id) });
  if (run.isLoading || trades.isLoading || curve.isLoading) return <LoadingState label="Loading backtest report" />;
  const error = run.error || trades.error || curve.error;
  if (error) return <ErrorState error={error} retry={() => { void Promise.all([run.refetch(), trades.refetch(), curve.refetch()]); }} />;
  const data = run.data!; const metrics = data.metrics;
  const classification = data.data_classification;
  const observations = curve.data ?? [];
  return <section><Link className="back-link" to="/backtests">← Backtest history</Link>{data.originating_idea_id && <p><Link to={`/ideas/${data.originating_idea_id}`}>Return to originating idea</Link></p>}<div className="page-heading"><div><p className="eyebrow">HYPOTHETICAL SIMULATION</p><h1>{data.strategy_name}</h1><p>{data.asset_symbols.join(", ")} against {data.benchmark_symbol} · {new Date(data.start_time).toLocaleDateString()} – {new Date(data.end_time).toLocaleDateString()}</p></div><span className="health"><i />{data.status}</span></div><div className="disclaimer"><strong>Hypothetical results · {classification ? `${classification} data` : "data classification unavailable"}</strong><p>Stored price bars and modeled execution. Review the provenance and assumptions before interpreting results.</p></div>
    <div className="metric-grid"><article className="metric"><span>Total return</span><strong>{metricText(metrics.total_return, true)}</strong></article><article className="metric"><span>Annualized return</span><strong>{metricText(metrics.annualized_return, true)}</strong></article><article className="metric"><span>Max drawdown</span><strong>{metricText(metrics.maximum_drawdown, true)}</strong></article><article className="metric"><span>Sharpe ratio</span><strong>{metricText(metrics.sharpe_ratio)}</strong></article></div>
    <div className="chart-grid"><article className="panel chart-panel"><div className="panel-title"><div><p className="eyebrow">EQUITY</p><h2>Portfolio value</h2></div><span className="tag">Final ${Number(data.final_equity).toLocaleString(undefined, { maximumFractionDigits: 2 })}</span></div><Sparkline label="Equity curve" values={observations.map(point => Number(point.equity))} /></article><article className="panel chart-panel"><div className="panel-title"><div><p className="eyebrow">BENCHMARK</p><h2>{data.benchmark_symbol} comparison</h2></div><span className="tag">{metricText(metrics.benchmark_return, true)}</span></div><Sparkline label="Benchmark curve" color="var(--chart-volume)" values={observations.map(point => Number(point.benchmark_value))} /></article><article className="panel chart-panel"><div className="panel-title"><div><p className="eyebrow">RISK</p><h2>Drawdown</h2></div><span className="tag">Max {metricText(metrics.maximum_drawdown, true)}</span></div><Sparkline label="Drawdown chart" color="var(--danger)" values={observations.map(point => Number(point.drawdown))} /></article></div>
    <details className="panel disclosure-panel" onToggle={event => setShowObservations(event.currentTarget.open)}>
      <summary>Chart data</summary>
      {showObservations && (observations.length ? <ReportTable label="Backtest chart observations">
        <thead><tr><th scope="col">Time (UTC)</th><th scope="col" className="number">Equity (USD)</th>
          <th scope="col" className="number">Benchmark (USD)</th><th scope="col" className="number">Drawdown</th></tr></thead>
        <tbody>{observations.map(point => <tr key={point.event_time}>
          <th scope="row" className="data-row-heading"><time dateTime={point.event_time}>{marketTime(point.event_time)} UTC</time></th>
          <td className="number">{marketPrice(point.equity, "USD")}</td>
          <td className="number">{marketPrice(point.benchmark_value, "USD")}</td>
          <td className="number">{metricText(point.drawdown, true)}</td>
        </tr>)}</tbody>
      </ReportTable> : <EmptyState title="No chart observations" detail="This backtest has no stored equity points." />)}
    </details>
    <div className="panel-grid"><article className="panel"><div className="panel-title"><h2>Execution assumptions</h2></div><dl className="detail-list">{Object.entries(data.execution_assumptions).map(([key, value]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{String(value)}</dd></div>)}</dl></article><article className="panel"><div className="panel-title"><h2>Strategy parameters</h2></div><pre className="configuration">{JSON.stringify(data.strategy_configuration, null, 2)}</pre></article><article className="panel"><div className="panel-title"><h2>Provenance</h2></div><dl className="detail-list"><div><dt>App version</dt><dd>v{data.application_version}</dd></div><div><dt>Strategy version</dt><dd>{data.strategy_version_id.slice(0, 8)}</dd></div><div><dt>Data sources</dt><dd>{data.data_source_identifiers.length}</dd></div><div><dt>Classification</dt><dd>{classification ?? "Unavailable"}</dd></div><div><dt>Import jobs</dt><dd>{data.import_job_identifiers?.length ?? "Unavailable"}</dd></div><div><dt>Calendar</dt><dd>{data.calendar_code ?? "Unavailable"}</dd></div></dl><p><Link to={`/backtests/${id}/manifest`}>Reproducibility manifest</Link> · <Link to={`/backtests/${id}/validation`}>Validation report</Link></p></article></div>
    <h2 className="section-title">Trades</h2><ReportTable label="Simulated backtest trades"><thead><tr><th scope="col">Execution (UTC)</th><th scope="col">Symbol</th><th scope="col">Side</th><th scope="col" className="number">Quantity</th><th scope="col" className="number">Price</th><th scope="col" className="number">Fees</th><th scope="col">Reason</th></tr></thead><tbody>{trades.data!.map(trade => <tr key={trade.id}><td><time dateTime={trade.execution_time}>{marketTime(trade.execution_time)} UTC</time></td><td>{trade.symbol}</td><td><span className={`side ${trade.side}`}>{trade.side}</span></td><td className="number">{Number(trade.quantity).toFixed(4)}</td><td className="number">${Number(trade.price).toFixed(2)}</td><td className="number">${Number(trade.fees).toFixed(2)}</td><td>{trade.reason}</td></tr>)}</tbody></ReportTable>
  </section>;
}
