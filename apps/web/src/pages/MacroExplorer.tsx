import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import type { WorldObservation, WorldSeries } from "../types";

function VintageHistory({ series }: { series: WorldSeries }) {
  const [cutoff, setCutoff] = useState("");
  const [limit, setLimit] = useState(50);
  const asOf = cutoff ? new Date(cutoff + "Z").toISOString() : "";
  const history = useQuery({
    queryKey: ["macro-observations", series.id, asOf],
    queryFn: () => asOf
      ? api.macroAsOf(series.id, asOf)
      : api.macroObservations(series.id),
  });
  const rows: WorldObservation[] = history.data?.items ?? [];
  return <article className="panel">
    <h2>{series.external_id} · {series.title}</h2>
    <p>{series.units} · {series.frequency}</p>
    <label>Historical cutoff (UTC)<input type="datetime-local" value={cutoff}
      onChange={event => { setCutoff(event.target.value); setLimit(50); }} /></label>
    <p role="status">{asOf
      ? `Showing only vintages eligible at ${asOf}.`
      : "Showing stored releases and revisions. Set a cutoff for point-in-time research."}</p>
    {history.isLoading ? <LoadingState label="Loading observations" />
      : history.error ? <ErrorState error={history.error} />
      : rows.length === 0 ? <EmptyState title="No eligible observations" detail="Try a different series or cutoff." />
      : <><div className="table-wrap"><table>
        <caption>Observations and revision dates (UTC)</caption>
        <thead><tr><th scope="col">Observation</th><th scope="col">Revision</th><th scope="col">Value</th><th scope="col">Eligible from</th><th scope="col">Quality flags</th>{asOf && <th scope="col">Observation ID</th>}</tr></thead>
        <tbody>{rows.slice(-limit).map(row => <tr key={row.id}>
          <td>{row.observation_time}</td><td>{row.revision_time}</td>
          <td>{row.numeric_value ?? "Missing"}</td><td>{row.simulation_eligible_time}</td>
          <td>{row.quality_flags.join(", ") || "None recorded"}</td>{asOf && <td><code>{row.id}</code></td>}
        </tr>)}</tbody>
      </table></div>
      {rows.length > limit && <button type="button" onClick={() => setLimit(limit + 50)}>Show older observations</button>}</>}
  </article>;
}

export function MacroExplorer() {
  const [selected, setSelected] = useState("");
  const query = useQuery({ queryKey: ["macro-series"], queryFn: api.macroSeries });
  if (query.isLoading) return <LoadingState label="Loading macro series" />;
  if (query.error) return <ErrorState error={query.error} />;
  const items = query.data?.items ?? [];
  const series = items.find(item => item.id === selected) ?? items[0];
  return <section><div className="page-heading"><div><p className="eyebrow">FRED · ALFRED</p><h1>Macro &amp; vintage explorer</h1></div></div>
    {!series ? <EmptyState title="No macro series" detail="Import authorized series to browse their observations." /> :
      <><label>Series<select value={series.id} onChange={event => setSelected(event.target.value)}>
        {items.map(item => <option value={item.id} key={item.id}>{item.external_id} · {item.title}</option>)}
      </select></label><VintageHistory series={series} key={series.id} /></>}
  </section>;
}
