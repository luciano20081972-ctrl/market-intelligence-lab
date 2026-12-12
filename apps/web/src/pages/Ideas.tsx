import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { api } from "../api";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import type { LinkedInvestmentCase, IdeaPaperOutcome } from "../types";

const horizons = ["UNSPECIFIED", "INTRADAY_DAY", "SWING", "LONG_TERM"];

export function Ideas() {
  const client = useQueryClient(); const [params] = useSearchParams(); const [creating, setCreating] = useState(Boolean(params.get("asset_id")));
  const ideas = useQuery({ queryKey: ["ideas"], queryFn: api.ideas });
  const create = useMutation({ mutationFn: api.createIdea, onSuccess: async () => { await client.invalidateQueries({ queryKey: ["ideas"] }); setCreating(false); } });
  if (ideas.isLoading) return <LoadingState label="Loading ideas" />;
  if (ideas.error) return <ErrorState error={ideas.error} retry={() => { void ideas.refetch(); }} />;
  const items = ideas.data ?? [];
  return <section><div className="page-heading"><div><p className="eyebrow">INVESTIGATION · NOT RECOMMENDATION</p><h1>Ideas</h1><p>Keep an investigation, its risks, invalidation condition, and explicit decision together.</p></div><button onClick={() => setCreating(true)}>Create idea</button></div>
    {creating && <IdeaForm assetId={params.get("asset_id")} assetSymbol={params.get("symbol")} pending={create.isPending} onCancel={() => setCreating(false)} onSubmit={payload => create.mutate(payload)} />}
    {create.error && <ErrorState error={create.error} />}
    {!items.length ? <EmptyState title="No ideas yet" detail="Create an investigation from here or from a security in Explore." /> : <div className="source-grid">{items.map(item => <article className="panel" key={item.id}><p className="eyebrow">{item.asset_symbol ?? "NO ASSOCIATED SECURITY"} · {item.lifecycle}</p><h2>{item.title}</h2><p>{item.thesis}</p><p><span className="tag">{item.horizon.replaceAll("_", " ")}</span> <span className="tag">{item.decision.replaceAll("_", " ")}</span></p><Link to={`/ideas/${item.id}`}>Open idea</Link></article>)}</div>}
  </section>;
}

function IdeaForm({ assetId, assetSymbol, pending, onCancel, onSubmit }: { assetId: string | null; assetSymbol: string | null; pending: boolean; onCancel: () => void; onSubmit: (payload: Record<string, unknown>) => void }) {
  return <form className="panel research-form" onSubmit={event => { event.preventDefault(); const data = new FormData(event.currentTarget); onSubmit({ asset_id: assetId ?? undefined, title: data.get("title"), thesis: data.get("thesis"), supporting_reasoning: data.get("supporting_reasoning") || null, risks: data.get("risks") || null, invalidation_condition: data.get("invalidation_condition") || null, horizon: data.get("horizon") }); }}><h2>Create an idea {assetSymbol ? `for ${assetSymbol}` : ""}</h2>{assetSymbol && <p className="muted">The canonical asset relationship is carried from Explore.</p>}<div className="form-grid two"><label><span>Title</span><input name="title" required /></label><label><span>Horizon</span><select name="horizon">{horizons.map(value => <option key={value}>{value}</option>)}</select></label><label className="parameter-field"><span>Thesis</span><textarea name="thesis" required /></label><label className="parameter-field"><span>Supporting reasoning</span><textarea name="supporting_reasoning" /></label><label className="parameter-field"><span>Risks or counter-evidence</span><textarea name="risks" /></label><label className="parameter-field"><span>Invalidation condition</span><textarea name="invalidation_condition" /></label></div><div className="form-actions"><button type="button" onClick={onCancel}>Cancel</button><button className="primary" disabled={pending}>{pending ? "Saving…" : "Save idea"}</button></div></form>;
}

function paperValue(value: string | null | undefined) { return value ?? "Unavailable"; }

function PaperOutcome({ outcome }: { outcome: IdeaPaperOutcome }) {
  const position = outcome.current_position_status === "OPEN" ? <><p>Current portfolio position: {paperValue(outcome.current_position_quantity)} at average cost {paperValue(outcome.current_position_average_cost)}; mark {paperValue(outcome.current_position_mark_price)}.</p><p className="muted">Position P&amp;L is shared portfolio data, not attributable to this Idea: realized {paperValue(outcome.current_position_realized_pnl)}, unrealized {paperValue(outcome.current_position_unrealized_pnl)}.</p></> : <p>Current position: {outcome.current_position_status.toLowerCase()}. Position values are unavailable.</p>;
  return <li><strong>{outcome.symbol} · {outcome.side.toUpperCase()} · {outcome.order_status.toUpperCase()}</strong><br />Execution decision: {outcome.execution_decision} · {new Date(outcome.execution_recorded_at).toLocaleString()}<br />Submitted {new Date(outcome.submitted_at).toLocaleString()} · requested {outcome.requested_quantity} · filled {outcome.filled_quantity} · average fill {paperValue(outcome.average_fill_price)}{outcome.rejection_reason && <><br />Rejection: {outcome.rejection_reason}</>}{outcome.cancelled_at && <><br />Cancelled {new Date(outcome.cancelled_at).toLocaleString()}</>}<br /><Link to={`/paper-portfolios/${outcome.portfolio_id}`}>Open {outcome.portfolio_name} portfolio</Link><details><summary>Execution decision snapshot</summary><p>Asset: {paperValue(outcome.decision_context.asset_symbol)} · Horizon: {paperValue(outcome.decision_context.horizon)}</p><p>Thesis: {paperValue(outcome.decision_context.thesis)}</p><p>Invalidation: {paperValue(outcome.decision_context.invalidation_condition)}</p></details>{position}<p className="muted">Idea-attributable P&amp;L: Unavailable. This system does not allocate shared portfolio positions or P&amp;L to individual orders.</p></li>;
}

function LinkedCaseFields({ evidence, backtests }: { evidence: string[]; backtests: string[] }) {
  const portfolios = useQuery({ queryKey: ["paper-portfolios"], queryFn: api.paperPortfolios });
  return <fieldset>
    <legend>Save a linked no-action investment case</legend>
    <p>Set the decision to NO_TRADE and use the supporting reasoning and risk fields to interpret the analysis.</p>
    <label>Research cutoff (UTC)<input name="case_cutoff" type="datetime-local" required /></label>
    <label>Observation ID from the <Link to="/world-data/macro">macro explorer</Link>
      <input name="observation_id" required />
    </label>
    <label>Linked evidence<select name="evidence_id" required>
      <option value="">Select evidence</option>{[...new Set(evidence)].map(id => <option key={id}>{id}</option>)}
    </select></label>
    <label>Historical test<select name="backtest_id" required>
      <option value="">Select a test</option>{backtests.map(id => <option key={id}>{id}</option>)}
    </select></label>
    <label>Paper portfolio<select name="portfolio_id" required>
      <option value="">Select a portfolio</option>{portfolios.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>
    {portfolios.error && <ErrorState error={portfolios.error} />}
    <label>Conclusion<textarea name="conclusion" required maxLength={4000} /></label>
  </fieldset>;
}

function SavedCase({ saved, symbol }: { saved: LinkedInvestmentCase; symbol?: string }) {
  return <details><summary>Saved investment case for {symbol}</summary>
      <p>{saved.conclusion}</p>
      <p>{saved.macro_series} at {saved.cutoff}: {saved.macro_value}. Observation {saved.macro_observed_at}. Revision {saved.macro_revised_at}. Eligible {saved.macro_eligible_at}. Manifest <code>{saved.macro_manifest_id}</code></p>
      <p>Evidence {saved.evidence_source} · <code>{saved.evidence_checksum}</code></p>
      <p><Link to={`/backtests/${saved.backtest_id}`}>Open historical test</Link> · {saved.analysis_classification}</p>
      <p>Assumptions: {saved.analysis_assumptions}</p><p>Downside: {saved.analysis_downside}</p>
      <p><Link to={`/paper-portfolios/${saved.portfolio_id}`}>{saved.portfolio_name}</Link> · {saved.portfolio_implication}</p>
    </details>;
}

export function IdeaDetail() {
  const [linkedCase, setLinkedCase] = useState(false);
  const { id = "" } = useParams(); const client = useQueryClient();
  const query = useQuery({ queryKey: ["idea", id], queryFn: () => api.idea(id), enabled: Boolean(id) });
  const history = useQuery({ queryKey: ["idea-history", id], queryFn: () => api.ideaHistory(id), enabled: Boolean(id) });
  const update = useMutation({ mutationFn: (payload: Record<string, unknown>) => api.updateIdea(id, payload), onSuccess: async () => { await Promise.all([client.invalidateQueries({ queryKey: ["idea", id] }), client.invalidateQueries({ queryKey: ["idea-history", id] }), client.invalidateQueries({ queryKey: ["ideas"] })]); } });
  if (query.isLoading || history.isLoading) return <LoadingState label="Loading idea" />;
  if (query.error || history.error) return <ErrorState error={(query.error || history.error)!} retry={() => { void Promise.all([query.refetch(), history.refetch()]); }} />;
  const item = query.data!; const provenance = history.data!;
  return <section className="narrow"><Link className="back-link" to="/ideas">← Ideas</Link><div className="page-heading"><div><p className="eyebrow">{item.asset_symbol ?? "NO ASSOCIATED SECURITY"} · {item.lifecycle}</p><h1>{item.title}</h1><p>{item.thesis}</p></div></div><form className="panel" onSubmit={event => { event.preventDefault(); const data = new FormData(event.currentTarget); const decision = String(data.get("decision")); const linked_case = linkedCase ? {
    cutoff: new Date(String(data.get("case_cutoff")) + "Z").toISOString(),
    observation_id: data.get("observation_id"),
    evidence_id: data.get("evidence_id"),
    backtest_id: data.get("backtest_id"),
    portfolio_id: data.get("portfolio_id"),
    conclusion: data.get("conclusion"),
  } : undefined; update.mutate({ linked_case, supporting_reasoning: data.get("supporting_reasoning") || null, risks: data.get("risks") || null, invalidation_condition: data.get("invalidation_condition") || null, horizon: data.get("horizon"), lifecycle: decision === "UNDECIDED" ? data.get("lifecycle") : "DECIDED", decision }); }}><div className="form-grid two"><label className="parameter-field"><span>Supporting reasoning</span><textarea name="supporting_reasoning" defaultValue={item.supporting_reasoning ?? ""} /></label><label className="parameter-field"><span>Risks or counter-evidence</span><textarea name="risks" defaultValue={item.risks ?? ""} /></label><label className="parameter-field"><span>Invalidation condition</span><textarea name="invalidation_condition" defaultValue={item.invalidation_condition ?? ""} /></label><label><span>Horizon</span><select name="horizon" defaultValue={item.horizon}>{horizons.map(value => <option key={value}>{value}</option>)}</select></label><label><span>Lifecycle</span><select name="lifecycle" defaultValue={item.lifecycle}>{["DRAFT", "RESEARCHING", "READY_TO_TEST", "DECIDED", "CLOSED"].map(value => <option key={value}>{value}</option>)}</select></label><label><span>Decision</span><select name="decision" defaultValue={item.decision}><option>UNDECIDED</option><option>TRADE</option><option>NO_TRADE</option></select></label></div><label><input type="checkbox" checked={linkedCase} onChange={event => setLinkedCase(event.target.checked)} /> Include linked investment case</label>{linkedCase && <LinkedCaseFields evidence={provenance.evidence.map(link => link.evidence_id)} backtests={provenance.backtest_ids} />}<div className="form-actions"><Link to={`/strategies?idea_id=${item.id}`}>Test this idea</Link><button className="primary" disabled={update.isPending}>{update.isPending ? "Saving…" : "Save decision record"}</button></div>{update.error && <ErrorState error={update.error} />}</form><section className="panel"><h2>Decision history</h2>{provenance.decisions.length ? <ul>{provenance.decisions.map(record => <li key={record.id}>{record.decision.replaceAll("_", " ")} · {new Date(record.recorded_at).toLocaleString()}{record.decision_context.linked_case && <SavedCase saved={record.decision_context.linked_case} symbol={record.decision_context.asset_symbol} />}</li>)}</ul> : <p className="muted">No explicit decision history yet.</p>}<h2>Historical tests</h2>{provenance.backtest_ids.length ? <ul>{provenance.backtest_ids.map(runId => <li key={runId}><Link to={`/backtests/${runId}`}>Open historical test</Link></li>)}</ul> : <p className="muted">No historical tests linked.</p>}<h2>Paper outcome</h2><p>Current Idea decision: {item.decision}. Execution decisions below are preserved at order submission.</p>{provenance.paper_outcomes.length ? <ul>{provenance.paper_outcomes.map(outcome => <PaperOutcome key={outcome.order_id} outcome={outcome} />)}</ul> : <p className="muted">No paper orders linked to a recorded decision.</p>}<h2>Evidence</h2>{provenance.evidence.length ? <ul>{provenance.evidence.map(link => <li key={link.id}>{link.relationship.toLowerCase()} evidence <code>{link.evidence_id.slice(0, 8)}</code></li>)}</ul> : <p className="muted">No evidence linked.</p>}</section>{item.decision === "TRADE" ? item.asset_id ? <article className="panel"><p className="eyebrow">PAPER TRADING · EXPLICIT REVIEW REQUIRED</p><h2>Decision recorded: TRADE</h2><p>Prepare a simulated order with this Idea as context. You will choose the portfolio, side, quantity, order type, and any prices before an explicit submission.</p><Link className="button primary" to={`/paper-portfolios?idea_id=${item.id}`}>Prepare paper trade</Link></article> : <p className="platform-note" role="alert">TRADE is recorded, but a canonical asset is required before paper-trade preparation.</p> : item.decision === "NO_TRADE" ? <p className="platform-note"><strong>NO_TRADE is a valid completed decision.</strong> Paper trading is not offered for this Idea.</p> : <p className="platform-note">Record an explicit TRADE decision before preparing a paper trade. This decision does not create an order.</p>}</section>;
}
