import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { marketTime, statusText } from "../marketPresentation";

export function DataSources() {
  const query = useQuery({ queryKey: ["sources"], queryFn: api.dataSources });
  return <section>
    <div className="page-heading"><div><h1>Data sources</h1><p>Review source identity, freshness, coverage, and usage restrictions.</p></div></div>
    {query.isLoading ? <LoadingState label="Loading providers" />
      : query.error ? <ErrorState error={query.error} retry={() => { void query.refetch(); }} />
      : !query.data?.length ? <EmptyState title="No data providers" detail="Provider records appear after approved data sources are configured." />
      : <div className="source-grid">{query.data.map(source => <article className="panel" key={source.id}>
        <div className="panel-title"><h2>{source.name}</h2><span className="tag">{statusText(source.health)}</span></div>
        <dl className="detail-list">
          <div><dt>Source type</dt><dd>{source.provider_type === "synthetic" ? "Synthetic demonstration" : statusText(source.provider_type)}</dd></div>
          <div><dt>Enabled</dt><dd>{source.is_enabled ? "Yes" : "No"}</dd></div>
          <div><dt>Stored records</dt><dd>{source.stored_records.toLocaleString()}</dd></div>
          <div><dt>Last retrieval</dt><dd>{source.last_successful_retrieval
            ? <time dateTime={source.last_successful_retrieval}>{marketTime(source.last_successful_retrieval)} UTC</time>
            : "No successful retrieval recorded"}</dd></div>
          <div><dt>Freshness</dt><dd>{statusText(source.freshness_status)}</dd></div>
        </dl>
        <p className="license-note">{source.license_notes}</p>
      </article>)}</div>}
  </section>;
}
