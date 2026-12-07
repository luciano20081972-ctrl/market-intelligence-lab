import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { api } from "../api";
import { ErrorState, LoadingState } from "../components/States";
import { marketTime } from "../marketPresentation";
import type { WorldDataSourceHealth } from "../types";

const freshnessLabels: Record<WorldDataSourceHealth["freshness"], string> = {
  "never-imported": "No stored import",
  "no-accepted-records": "Latest import has no accepted records",
  "invalid-retrieval-time": "Invalid retrieval timestamp",
  "cadence-unknown": "Review cadence unknown",
  "stale-retrieval": "Retrieval overdue",
  "within-retrieval-window": "Within retrieval review window",
};

function Timestamp({ value }: { value: string | null }) {
  return value
    ? <time dateTime={value}>{marketTime(value)} UTC</time>
    : "Unavailable";
}

export function WorldDataSourceDetail() {
  const id = useParams().id ?? "";
  const health = useQuery({
    queryKey: ["world-source-health", id],
    queryFn: () => api.worldDataSourceHealth(id),
  });
  if (health.isLoading) return <LoadingState label="Loading source health" />;
  if (health.error) return <ErrorState error={health.error} retry={() => { void health.refetch(); }} />;
  const source = health.data!;
  return <section>
    <div className="page-heading"><div>
      <h1>{source.title}</h1>
      <p>{source.provider} · {source.temporal_mode}</p>
    </div></div>
    <article className="panel">
      <h2>Source evidence</h2>
      <dl className="detail-list">
        <div><dt>Parser evidence</dt><dd>{source.fixture_verified ? "Fixture-tested" : "Registered only"}</dd></div>
        <div><dt>Live provider</dt><dd>{source.live_verified ? "Verified" : "Unverified"}</dd></div>
        <div><dt>Usage policy</dt><dd>{source.license}</dd></div>
      </dl>
    </article>
    <article className="panel">
      <h2>Latest stored import</h2>
      <dl className="detail-list">
        <div><dt>Retrieval status</dt><dd>{freshnessLabels[source.freshness] ?? "Unknown"}</dd></div>
        {source.retrieval_review_days != null && <div>
          <dt>Retrieval review window</dt><dd>{source.retrieval_review_days} days</dd>
        </div>}
        <div><dt>Last retrieval</dt><dd><Timestamp value={source.last_retrieval} /></dd></div>
        <div><dt>Coverage start</dt><dd><Timestamp value={source.coverage_start} /></dd></div>
        <div><dt>Coverage end</dt><dd><Timestamp value={source.coverage_end} /></dd></div>
        {source.latest_manifest_id && <>
          <div><dt>Accepted records</dt><dd>{source.accepted_count?.toLocaleString() ?? "Unavailable"}</dd></div>
          <div><dt>Rejected records</dt><dd>{source.rejected_count?.toLocaleString() ?? "Unavailable"}</dd></div>
        </>}
      </dl>
      <p>Retrieval status measures when MIL stored the import. Check the coverage dates separately.</p>
      {source.latest_manifest_id && <Link to={`/world-data/manifests/${encodeURIComponent(source.latest_manifest_id)}`}>View import manifest</Link>}
    </article>
  </section>;
}
