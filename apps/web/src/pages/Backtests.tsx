import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api";
import { ReportTable } from "../components/ReportTable";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { marketPrice, marketTime, metricText } from "../marketPresentation";

export function Backtests() {
  const query = useQuery({ queryKey: ["backtests"], queryFn: api.backtests });
  return <section>
    <div className="page-heading">
      <div><h1>Backtests</h1><p>Compare hypothetical runs and open their strategy, market data, and execution assumptions.</p></div>
      <Link className="button primary" to="/strategies">New backtest</Link>
    </div>
    {query.isLoading ? <LoadingState label="Loading backtest history" />
      : query.error ? <ErrorState error={query.error} retry={() => { void query.refetch(); }} />
      : !query.data?.items.length ? <EmptyState title="No backtests yet" detail="Open Strategy Lab to run a simulation." />
      : <ReportTable label="Backtest history">
        <thead><tr>
          <th scope="col">Strategy</th><th scope="col">Universe</th><th scope="col">Period (UTC)</th>
          <th scope="col" className="number">Final equity (USD)</th><th scope="col" className="number">Return</th><th scope="col">Status</th>
        </tr></thead>
        <tbody>{query.data.items.map(run => <tr key={run.id}>
          <th scope="row" className="data-row-heading">
            <Link className="symbol" to={`/backtests/${run.id}`}>{run.strategy_name}</Link>
            <small><time dateTime={run.created_at}>{marketTime(run.created_at)} UTC</time></small>
          </th>
          <td>{run.asset_symbols.join(", ")}</td>
          <td>{run.start_time.slice(0, 10)} to {run.end_time.slice(0, 10)}</td>
          <td className="number">{marketPrice(run.final_equity, "USD")}</td>
          <td className="number">{metricText(run.metrics.total_return, true)}</td>
          <td><span className="tag">{run.status}</span></td>
        </tr>)}</tbody>
      </ReportTable>}
  </section>;
}
