import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { marketPrice, marketTime, statusText } from "../marketPresentation";

const chartDate = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const chartTick = { fill: "var(--muted)", fontSize: 12 };
const tooltip = { background: "var(--surface)", color: "var(--text)", border: "1px solid var(--control-border)" };

export function AssetDetail() {
  const { symbol = "" } = useParams();
  const [range, setRange] = useState(90);
  const [showAll, setShowAll] = useState(false);
  const asset = useQuery({ queryKey: ["asset", symbol], queryFn: () => api.asset(symbol) });
  const prices = useQuery({ queryKey: ["prices", symbol], queryFn: () => api.prices(symbol) });
  const companies = useQuery({ queryKey: ["sec-companies"], queryFn: () => api.secCompanies(), enabled: Boolean(asset.data) });
  const matchingCompanies = companies.data?.items.filter(company => company.tickers.includes(symbol.toUpperCase())) ?? [];
  const companyIds = matchingCompanies.map(company => company.id);
  const filings = useQuery({ queryKey: ["sec-filings", symbol], queryFn: () => api.secFilings(), enabled: companyIds.length > 0 });
  if (asset.isLoading || prices.isLoading) return <LoadingState label={`Loading ${symbol}`} />;
  const error = asset.error || prices.error;
  if (error) return <ErrorState error={error} retry={() => { void Promise.all([asset.refetch(), prices.refetch()]); }} />;
  if (!asset.data || !prices.data) return <EmptyState title="No security found" detail="Return to the asset explorer and select a security." />;

  const security = asset.data;
  const ideaLink = `/ideas?${new URLSearchParams({ asset_id: security.id, symbol: security.symbol })}`;
  const relatedFilings = filings.data?.items.filter(filing => companyIds.includes(filing.company_id)).slice(0, 3) ?? [];
  const rows = prices.data.items.slice(0, range);
  const latest = rows[0];
  const oldest = rows.at(-1);
  const sources = [...new Set(rows.map(bar => bar.source_name))];
  const classifications = new Set(rows.map(bar => bar.is_demonstration_data));
  const classification = classifications.size > 1
    ? "Mixed demonstration and other stored data" : latest?.is_demonstration_data ? "Synthetic demonstration" : "Stored market data";
  const chart = [...rows].reverse().map(bar => ({ date: chartDate.format(new Date(bar.event_time)), close: Number(bar.close), volume: bar.volume }));

  return <section className="asset-detail">
    <Link className="back-link" to="/assets">← Asset explorer</Link>
    <div className="asset-hero">
      <div><div className="symbol-line"><h1>{security.symbol}</h1><span className="tag">{security.asset_type}</span></div>
        <p>{security.name}</p>
        <div className="metadata"><span>{security.exchange}</span><span>{security.currency}</span>
          {security.sector && <span>{security.sector}</span>}{security.industry && <span>{security.industry}</span>}
        </div>
      </div>
      <div className="quote"><span>{latest?.is_demonstration_data ? "Latest demonstration close" : "Latest stored close"}</span>
        <strong>{latest ? marketPrice(latest.close, security.currency) : "Unavailable"}</strong>
        <small>{latest ? <time dateTime={latest.event_time}>{marketTime(latest.event_time)} UTC</time> : "No stored bars"}</small>
      </div>
    </div>
    {latest && oldest ? <>
      <figure className="panel chart-panel" aria-labelledby="price-heading" aria-describedby="price-description">
        <div className="panel-title">
          <div><h2 id="price-heading">Price and volume history</h2><p className="muted">Daily close in {security.currency} · Volume in shares</p></div>
          <div className="range-buttons" role="group" aria-label="Number of price bars">{[30, 90, 120].map(count =>
            <button type="button" aria-pressed={range === count} onClick={() => { setRange(count); setShowAll(false); }} key={count}>{count} bars</button>,
          )}</div>
        </div>
        <div aria-hidden="true">
          <div className="chart"><ResponsiveContainer width="100%" height={250}>
            <LineChart data={chart} accessibilityLayer={false}>
              <CartesianGrid stroke="var(--line)" vertical={false} />
              <XAxis dataKey="date" tick={chartTick} minTickGap={32} />
              <YAxis domain={["auto", "auto"]} tick={chartTick} width={50} />
              <Tooltip contentStyle={tooltip} labelStyle={{ color: "var(--text)" }} />
              <Line type="monotone" dataKey="close" name={`Close (${security.currency})`} stroke="var(--accent)" dot={false} strokeWidth={2} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer></div>
          <div className="chart volume"><ResponsiveContainer width="100%" height={95}>
            <BarChart data={chart} accessibilityLayer={false}>
              <XAxis dataKey="date" hide /><YAxis hide />
              <Tooltip contentStyle={tooltip} labelStyle={{ color: "var(--text)" }} />
              <Bar dataKey="volume" name="Volume (shares)" fill="var(--chart-volume)" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer></div>
        </div>
        <figcaption id="price-description"><strong>{rows.length} daily bars</strong> from {day.format(new Date(oldest.event_time))} to {day.format(new Date(latest.event_time))} (UTC). Prices from {sources.join(", ")}. See the <a href="#price-data-table">price data table</a> for individual observations.</figcaption>
      </figure>
      <section className="panel provenance" aria-labelledby="provenance-heading">
        <div className="panel-title"><h2 id="provenance-heading">Source and freshness</h2><span className="tag">{statusText(security.freshness)}</span></div>
        <dl className="detail-list compact">
          <div><dt>Latest source</dt><dd>{latest.source_name}</dd></div>
          <div><dt>Classification</dt><dd>{classification}</dd></div>
          {([["Event time", latest.event_time], ["Publication time", latest.publication_time], ["Effective time", latest.effective_time], ["Retrieved", latest.retrieval_time]] as const).map(([label, timestamp]) =>
            <div key={label}><dt>{label}</dt><dd><time dateTime={timestamp}>{marketTime(timestamp)} UTC</time></dd></div>,
          )}
        </dl>
      </section>
      <section className="table-card price-data" aria-labelledby="price-data-table">
        <div className="table-title">
          <h2 id="price-data-table" tabIndex={-1}>Price data table</h2>
          {rows.length > 30 && <button type="button" aria-expanded={showAll} onClick={() => setShowAll(!showAll)}>{showAll ? "Show latest 30 bars" : `Show all ${rows.length} bars`}</button>}
        </div>
        <div className="table-wrap" role="region" aria-label="Daily price and volume observations" tabIndex={0}>
          <table>
            <caption className="sr-only">Daily stored prices in {security.currency} and volume in shares, newest first</caption>
            <thead><tr>{["Date (UTC)", "Open", "High", "Low", "Close", "Volume (shares)", "Source"].map((label, index) =>
              <th scope="col" className={index > 0 && index < 6 ? "number" : undefined} key={label}>{label}</th>,
            )}</tr></thead>
            <tbody>{(showAll ? rows : rows.slice(0, 30)).map(bar => <tr key={bar.id}>
              <th scope="row" className="data-row-heading"><time dateTime={bar.event_time}>{day.format(new Date(bar.event_time))}</time></th>
              {[bar.open, bar.high, bar.low, bar.close].map((value, index) => <td className="number" key={index}>{Number(value).toFixed(2)}</td>)}
              <td className="number">{bar.volume.toLocaleString()}</td>
              <td>{bar.source_name}<small>{bar.is_demonstration_data ? "Synthetic" : "Stored market data"}</small></td>
            </tr>)}</tbody>
          </table>
        </div>
      </section>
    </> : <EmptyState title="No stored prices" detail="This security is in the catalog. Price and volume history is unavailable." />}
    <section className="panel" aria-labelledby="stored-sec-heading">
      <h2 id="stored-sec-heading">Stored SEC records</h2>
      {companies.isLoading || filings.isLoading ? <LoadingState label="Loading stored SEC records" />
        : companies.error || filings.error ? <ErrorState error={(companies.error || filings.error)!}
          retry={() => { void (companies.error ? companies.refetch() : filings.refetch()); }} />
        : relatedFilings.length ? <ul>{relatedFilings.map(filing =>
          <li key={filing.id}><Link to={`/sec/filings/${filing.id}`}>{filing.form_type} · {marketTime(filing.accepted_at)} UTC</Link></li>)}</ul>
        : <p>No matching filings in the stored SEC results.</p>}
    </section>
    <section className="panel" aria-labelledby="next-research-heading">
      <h2 id="next-research-heading">Continue your research</h2>
      <div className="page-links"><Link to={ideaLink}>Create idea</Link><Link to="/watchlists">Add to a watchlist</Link><Link to="/test">Test a hypothesis</Link></div>
    </section>
  </section>;
}
