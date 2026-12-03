import { useMutation, useQuery } from "@tanstack/react-query";
import { FormEvent, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { api } from "../api";
import { AssetSearch } from "../components/AssetSearch";
import { ErrorState, LoadingState } from "../components/States";
import type { OrderPayload } from "../types";

export function SimulatedOrderTicket() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const ideaId = params.get("idea_id");
  const ideaQuery = ideaId ? `?${new URLSearchParams({ idea_id: ideaId })}` : "";
  const idea = useQuery({ queryKey: ["idea", ideaId], queryFn: () => api.idea(ideaId!), enabled: Boolean(ideaId) });
  const history = useQuery({ queryKey: ["idea-history", ideaId], queryFn: () => api.ideaHistory(ideaId!), enabled: idea.data?.decision === "TRADE" });
  const portfolio = useQuery({
    queryKey: ["paper-portfolio", id],
    queryFn: () => api.paperPortfolio(id),
    enabled: Boolean(ideaId),
  });
  const [selectedSymbol, setSymbol] = useState("");
  const symbol = ideaId ? idea.data?.asset_symbol ?? "" : selectedSymbol;
  const decision = history.data?.decisions[0];
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [type, setType] = useState<OrderPayload["order_type"]>("market");
  const [quantity, setQuantity] = useState("10");
  const [limit, setLimit] = useState("");
  const [stop, setStop] = useState("");
  const [clientOrderId] = useState(() => `ui-${crypto.randomUUID()}`);
  const order: OrderPayload = {
    client_order_id: clientOrderId, symbol, side, order_type: type, quantity,
    ...(type === "limit" || type === "stop_limit" ? { limit_price: limit } : {}),
    ...(type === "stop" || type === "stop_limit" ? { stop_price: stop } : {}),
    ...(decision?.decision === "TRADE" ? { originating_decision_id: decision.id } : {}),
  };
  const preview = useMutation({ mutationFn: (request: { portfolioId: string; order: OrderPayload }) =>
    api.previewOrder(request.portfolioId, request.order) });
  const submit = useMutation({ mutationFn: (value: OrderPayload) => api.submitOrder(id, value) });
  if (portfolio.isLoading || idea.isLoading || history.isLoading) return <LoadingState label="Loading order preparation" />;
  const error = portfolio.error || idea.error || history.error;
  if (error) return <ErrorState error={error} />;
  if (ideaId && (idea.data?.decision !== "TRADE" || !symbol || decision?.decision !== "TRADE")) {
    return <section className="narrow">
      <Link className="back-link" to={`/ideas/${ideaId}`}>← Return to idea</Link>
      <h1>Paper order preparation unavailable</h1>
      <p>A recorded TRADE decision and a canonical asset are required.</p>
    </section>;
  }
  const reviewed = preview.variables?.portfolioId === id
    && JSON.stringify(preview.variables.order) === JSON.stringify(order)
    ? preview.data : undefined;
  const canSubmit = Boolean(reviewed && reviewed.outcome !== "rejected" && !submit.isPending && !submit.data);
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (canSubmit) submit.mutate(order);
  };
  return <section className="narrow">
    <Link className="back-link" to={`/paper-portfolios/${id}${ideaQuery}`}>← Portfolio</Link>
    <div className="page-heading"><div><p className="eyebrow">SIMULATED EXECUTION</p><h1>Order ticket</h1><p>Preview risk checks and deterministic fill assumptions before submission.</p></div></div>
    {idea.data && <section className="panel"><h2>{idea.data.title}</h2><p>{idea.data.thesis}</p>
      <p>{idea.data.asset_symbol} · {idea.data.horizon.replaceAll("_", " ")}</p>
      {idea.data.invalidation_condition && <p>Invalidation condition: {idea.data.invalidation_condition}</p>}
    </section>}
    <form className="panel research-form" onSubmit={onSubmit}>
      <div className="form-grid two">
        {ideaId ? <label><span>Order asset</span><input readOnly value={symbol} /></label>
          : <AssetSearch label="Order asset" onSelect={asset => setSymbol(asset.symbol)} value={symbol} />}
        <label><span>Side</span><select aria-label="Order side" value={side} onChange={event => setSide(event.target.value as "buy" | "sell")}><option value="buy">Buy</option><option value="sell">Sell</option></select></label>
        <label><span>Order type</span><select aria-label="Order type" value={type} onChange={event => setType(event.target.value as OrderPayload["order_type"])}><option value="market">Market</option><option value="limit">Limit</option><option value="stop">Stop</option><option value="stop_limit">Stop limit</option></select></label>
        <label><span>Quantity</span><input aria-label="Order quantity" required type="number" min="0.00000001" step="any" value={quantity} onChange={event => setQuantity(event.target.value)} /></label>
        {(type === "limit" || type === "stop_limit") && <label><span>Limit price</span><input aria-label="Limit price" required type="number" min="0.01" step="any" value={limit} onChange={event => setLimit(event.target.value)} /></label>}
        {(type === "stop" || type === "stop_limit") && <label><span>Stop price</span><input aria-label="Stop price" required type="number" min="0.01" step="any" value={stop} onChange={event => setStop(event.target.value)} /></label>}
      </div>
      <p className="muted">Orders require a current, stored simulation price. Stale or unavailable prices are rejected.</p>
      <div className="form-actions"><button type="button" disabled={!symbol || preview.isPending || Boolean(submit.data)} onClick={() => preview.mutate({ portfolioId: id, order })}>Preview risk checks</button><button className="primary" type="submit" disabled={!canSubmit}>{submit.isPending ? "Submitting…" : "Submit simulated order"}</button></div>
    </form>
    {(preview.error || submit.error) && <ErrorState error={(preview.error || submit.error)!} />}
    {reviewed && <article className={`panel preview ${reviewed.outcome === "rejected" ? "rejected" : ""}`}><p className="eyebrow">PREVIEW · {reviewed.outcome}</p><h2>{reviewed.estimated_value ? `$${Number(reviewed.estimated_value).toFixed(2)} estimated value` : "PRICE DATA UNAVAILABLE OR STALE"}</h2><p>{reviewed.rejection_reasons.join(" ") || "All enabled portfolio risk checks passed."}</p></article>}
    {reviewed && <section className="panel">
      <h2>Review simulated order</h2>
      <dl className="detail-list">
        {portfolio.data && <div><dt>Portfolio</dt><dd>{portfolio.data.name}</dd></div>}
        <div><dt>Security</dt><dd>{order.symbol}</dd></div>
        <div><dt>Order</dt><dd>{order.side} · {order.order_type.replaceAll("_", " ")} · {order.quantity}</dd></div>
        {order.limit_price && <div><dt>Limit price</dt><dd>{order.limit_price}</dd></div>}
        {order.stop_price && <div><dt>Stop price</dt><dd>{order.stop_price}</dd></div>}
      </dl>
    </section>}
    {submit.data && <article className="panel preview"><p className="eyebrow">ORDER {submit.data.status}</p><h2>Simulation recorded</h2><p>{submit.data.rejection_reason ?? "The order passed risk validation and used stored market data."}</p><Link className="button" to={`/paper-portfolios/${id}`}>View portfolio</Link>{ideaId && <Link to={`/ideas/${ideaId}`}>Review idea outcomes</Link>}</article>}
  </section>;
}
