import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api";
import { ErrorState, LoadingState } from "../components/States";
import { marketTime } from "../marketPresentation";

const actions = [
  { to: "/watchlists", title: "View Watchlists", detail: "Open the companies and funds you follow." },
  { to: "/assets", title: "Research Markets", detail: "Find a security and inspect its available data." },
  { to: "/ideas", title: "Develop an Idea", detail: "Record a thesis and review evidence and decisions." },
  { to: "/strategies", title: "Test a Strategy", detail: "Set assumptions for a historical test." },
  { to: "/backtests", title: "Review Backtests", detail: "Check results, costs, and validation warnings." },
  { to: "/paper-portfolios", title: "Open Paper Portfolio", detail: "Review simulated positions and risk." },
];

export function Overview() {
  const info = useQuery({ queryKey: ["system-info"], queryFn: api.systemInfo });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const sources = useQuery({ queryKey: ["sources"], queryFn: api.dataSources });
  const foundation = useQuery({ queryKey: ["market-foundation"], queryFn: api.marketFoundation });
  const operations = useQuery({ queryKey: ["operations-center"], queryFn: api.operationsCenter });
  const error = info.error || health.error || sources.error || foundation.error;
  const coverage = foundation.data;
  const systemReady = health.data?.status === "healthy" && info.data?.database_health === "healthy";
  const metrics = coverage ? [
    ["Catalog securities", coverage.catalog_securities.toLocaleString()],
    ["Assets with history", coverage.historical_assets.toLocaleString()],
    ["Real price bars", coverage.real_price_bars.toLocaleString()],
    ["Active real-time symbols", coverage.realtime_active.toLocaleString()],
  ] : [];

  return <section className="overview">
    <div className="page-heading">
      <div><h1>Research dashboard</h1><p>Review market coverage, find your next research task, and check for operational alerts.</p></div>
    </div>
    {error ? <ErrorState error={error} retry={() => {
      void Promise.all([info.refetch(), health.refetch(), sources.refetch(), foundation.refetch(), operations.refetch()]);
    }} /> : info.isLoading || health.isLoading || sources.isLoading || foundation.isLoading
      ? <LoadingState label="Loading your dashboard" /> : <>
        <div className={`status-banner ${systemReady ? "ready" : "attention"}`} role="status">
          <div><strong>{systemReady ? "System ready" : "System needs attention"}</strong>
            <span>{systemReady ? "The application and research database are responding." : "Review the system status before starting new research."}</span>
          </div>
          <Link to="/status">View system status</Link>
        </div>
        <section className="panel dashboard-coverage" aria-labelledby="coverage-heading">
          <div className="panel-title">
            <div><h2 id="coverage-heading">Market coverage</h2><p className="muted">{coverage?.message}</p></div>
            {coverage && <span className="data-state">{coverage.operating_mode.replaceAll("_", " ")} mode</span>}
          </div>
          <dl className="coverage-metrics">{metrics.map(([label, value]) =>
            <div key={label}><dt>{label}</dt><dd>{value}</dd></div>,
          )}</dl>
        </section>
        <div className="dashboard-grid">
          <section className="panel" aria-labelledby="actions-heading">
            <h2 id="actions-heading">Getting started</h2>
            <ul className="work-list">{actions.map(action =>
              <li key={action.to}><Link to={action.to}><span><strong>{action.title}</strong><small>{action.detail}</small></span><span aria-hidden="true">→</span></Link></li>,
            )}</ul>
          </section>
          <div className="dashboard-status">
            <section className="panel" aria-labelledby="alerts-heading">
              <div className="panel-title"><h2 id="alerts-heading">Operations</h2><Link to="/operations">Review operations</Link></div>
              {operations.data ? <dl className="detail-list">
                <div><dt>Open alerts</dt><dd>{operations.data.open_alerts}</dd></div>
                <div><dt>Stale datasets</dt><dd>{operations.data.stale_datasets}</dd></div>
                {operations.data.maintenance.enabled && <div><dt>Maintenance enabled</dt><dd>{operations.data.maintenance.reason ?? "No reason recorded"}</dd></div>}
              </dl> : <p>{operations.isLoading ? "Checking operations…" : "Operational alerts are unavailable here."}</p>}
            </section>
            <section className="panel" aria-labelledby="freshness-heading">
              <div className="panel-title"><h2 id="freshness-heading">Data freshness</h2><Link to="/data-sources">Review market data</Link></div>
              {coverage && <p>Automatic refresh: {coverage.automatic_refresh.replaceAll("_", " ")}</p>}
              {sources.data?.length ? sources.data.map(source => <div className="source-row" key={source.id}>
                <div><strong>{source.name}</strong><small>{source.last_successful_retrieval
                  ? <>Last refreshed <time dateTime={source.last_successful_retrieval}>{marketTime(source.last_successful_retrieval)} UTC</time></>
                  : "No successful refresh recorded"}</small></div>
                <span className="data-state">{source.freshness_status.replaceAll("_", " ")}</span>
              </div>) : <p>No market data sources are configured yet.</p>}
            </section>
          </div>
        </div>
      </>}
    <p className="platform-note"><strong>Research and paper trading only.</strong> Market Intelligence Lab does not guarantee profits and does not automatically place real-money trades.</p>
  </section>;
}
