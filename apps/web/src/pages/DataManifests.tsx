import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { api } from "../api";
import { marketTime } from "../marketPresentation";
import { EmptyState, ErrorState, LoadingState } from "../components/States";

export function DataManifests() {
  const query = useQuery({ queryKey: ["data-manifests"], queryFn: api.dataManifests });
  if (query.isLoading) return <LoadingState label="Loading manifests" />;
  if (query.error) return <ErrorState error={query.error} retry={() => { void query.refetch(); }} />;
  return <section><div className="page-heading"><div><p className="eyebrow">PROVENANCE</p><h1>Data manifests</h1>
    <p>Immutable raw-object checksums and dataset-level quality counts.</p></div></div>
    {query.data!.total === 0 ? <EmptyState title="No manifests yet" detail="This workspace has no recorded raw-object manifests." /> :
      query.data!.items.map(item => <article className="panel" key={item.id}><h2>{item.dataset_id}</h2>
        <p>{item.record_count.toLocaleString()} records · retrieved <time dateTime={item.retrieval_time}>{marketTime(item.retrieval_time)} UTC</time></p>
        <Link to={`/world-data/manifests/${item.id}`}>Manifest detail</Link></article>)}</section>;
}

export function DataManifestDetail() {
  const id = useParams().id ?? "";
  const query = useQuery({ queryKey: ["data-manifest", id], queryFn: () => api.dataManifest(id) });
  if (query.isLoading) return <LoadingState label="Loading manifest" />;
  if (query.error) return <ErrorState error={query.error} retry={() => { void query.refetch(); }} />;
  return <section><div className="page-heading"><div><p className="eyebrow">IMMUTABLE MANIFEST</p><h1>{query.data!.dataset_id}</h1></div></div>
    <article className="panel">
      <h2>Manifest details</h2>
      <dl className="detail-list">
        <div><dt>Dataset</dt><dd>{query.data!.dataset_id}</dd></div>
        <div><dt>Source record</dt><dd>{query.data!.source_id}</dd></div>
        <div><dt>Retrieved</dt><dd><time dateTime={query.data!.retrieval_time}>{marketTime(query.data!.retrieval_time)} UTC</time></dd></div>
        <div><dt>Accepted records</dt><dd>{query.data!.accepted_count.toLocaleString()}</dd></div>
        <div><dt>Rejected records</dt><dd>{query.data!.rejected_count.toLocaleString()}</dd></div>
      </dl>
    </article>
    <details className="panel disclosure-panel"><summary>Raw manifest and checksum</summary>
      <pre className="json-block" role="region" aria-label="Raw data manifest" tabIndex={0}>{JSON.stringify(query.data, null, 2)}</pre>
    </details></section>;
}
