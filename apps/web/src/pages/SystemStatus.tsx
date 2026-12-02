import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { ErrorState, LoadingState } from "../components/States";
import { statusText } from "../marketPresentation";

export function SystemStatus() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000 });
  const info = useQuery({ queryKey: ["system-info"], queryFn: api.systemInfo });
  const error = health.error || info.error;
  const ready = health.data?.status === "healthy" && health.data?.database === "healthy"
    && info.data?.database_health === "healthy";
  return <section>
    <div className="page-heading"><div><h1>System status</h1><p>API, database, and runtime information reported by this workspace.</p></div></div>
    {error ? <ErrorState error={error} retry={() => { void Promise.all([health.refetch(), info.refetch()]); }} />
      : health.isLoading || info.isLoading ? <LoadingState label="Checking system health" />
      : health.data && info.data && <>
        <div className={`status-banner ${ready ? "ready" : "attention"}`} role="status">
          <strong>{ready ? "API and database healthy" : "System needs attention"}</strong>
        </div>
        <div className="source-grid">
          <article className="panel"><h2>API</h2><p className="status-text">{statusText(health.data.status)}</p><p>Version {health.data.version}</p></article>
          <article className="panel"><h2>Database</h2><p className="status-text">{statusText(info.data.database_health)}</p><p>{info.data.database_engine} engine</p></article>
          <article className="panel"><h2>Runtime</h2><p className="status-text">{info.data.environment}</p><p>Demonstration mode {info.data.demonstration_mode ? "enabled" : "disabled"}</p></article>
        </div>
      </>}
  </section>;
}
