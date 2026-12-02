import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { api } from "../api";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { marketPrice, marketTime, statusText } from "../marketPresentation";

const sorts = [["symbol", "Symbol"], ["name", "Name"], ["asset_type", "Asset type"], ["exchange", "Exchange"]];

export function AssetExplorer() {
  const [location, setLocation] = useSearchParams();
  const search = location.get("search") ?? "";
  const selectedSort = location.get("sort");
  const sort = sorts.find(([key]) => key === selectedSort)?.[0] ?? "symbol";
  const selectedStatus = location.get("status");
  const active = selectedStatus === "inactive" ? "false" : selectedStatus === "all" ? "" : "true";
  const requestedPage = Number(location.get("page"));
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const params = new URLSearchParams({ page: String(page), page_size: "10", sort_by: sort });
  if (search.trim()) params.set("search", search.trim());
  if (active) params.set("active", active);
  const query = useQuery({ queryKey: ["assets", params.toString()], queryFn: () => api.assets(params.toString()) });

  function filter(name: string, value: string) {
    const next = new URLSearchParams(location);
    if (value) next.set(name, value);
    else next.delete(name);
    next.delete("page");
    setLocation(next, { replace: true });
  }

  function goToPage(nextPage: number) {
    const next = new URLSearchParams(location);
    next.set("page", String(nextPage));
    setLocation(next);
  }

  const data = query.data;
  return <section>
    <div className="page-heading">
      <div><h1>Asset explorer</h1><p>Search stocks and ETFs, compare available coverage, and open the source and history for a security.</p></div>
    </div>
    <div className="toolbar asset-filters">
      <label className="search-field"><span>Symbol or company</span><input type="search" aria-label="Search assets" value={search} onChange={event => filter("search", event.target.value)} placeholder="Search assets" /></label>
      <label><span>Status</span><select aria-label="Asset status" value={active} onChange={event => filter("status", event.target.value === "true" ? "" : event.target.value === "false" ? "inactive" : "all")}>
        <option value="true">Active</option><option value="false">Inactive</option><option value="">All</option>
      </select></label>
      <label><span>Sort by</span><select aria-label="Sort assets" value={sort} onChange={event => filter("sort", event.target.value === "symbol" ? "" : event.target.value)}>
        {sorts.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      {(search || active !== "true" || sort !== "symbol" || page !== 1) &&
        <button type="button" onClick={() => setLocation({}, { replace: true })}>Reset filters</button>}
    </div>
    {query.error ? <ErrorState error={query.error} retry={() => { void query.refetch(); }} />
      : query.isLoading ? <LoadingState label="Loading assets" />
      : !data?.items.length ? <EmptyState title="No matching assets" detail="Try a broader symbol, company name, or asset status." />
      : <div className="table-card">
        <div className="table-wrap" role="region" aria-label="Asset results table" tabIndex={0}>
          <table>
            <caption className="sr-only">Matching securities, last stored price, source and availability</caption>
            <thead><tr><th scope="col">Security</th><th scope="col">Market</th><th scope="col">Coverage</th><th scope="col" className="number">Latest price</th><th scope="col">Feed and freshness</th></tr></thead>
            <tbody>{data.items.map(asset => <tr key={asset.id}>
              <th scope="row" className="data-row-heading"><Link className="symbol" to={`/assets/${asset.symbol}`}>{asset.symbol}</Link><small>{asset.name}</small></th>
              <td>{asset.exchange}<small>{asset.asset_type} · {asset.currency}</small></td>
              <td className="data-state">{statusText(asset.capability)}</td>
              <td className="number">{asset.latest_price !== null ? marketPrice(asset.latest_price, asset.currency) : "Unavailable"}
                {asset.latest_price_time && <small><time dateTime={asset.latest_price_time}>{marketTime(asset.latest_price_time)} UTC</time></small>}
              </td>
              <td className="data-state">{asset.is_demonstration_data ? "Synthetic demonstration" : statusText(asset.feed)}
                <small>{statusText(asset.freshness)}{asset.provider ? ` · ${asset.provider}` : ""}</small>
              </td>
            </tr>)}</tbody>
          </table>
        </div>
        <div className="pagination"><span role="status">Page {data.pagination.page} of {data.pagination.pages || 1} · {data.pagination.total} {data.pagination.total === 1 ? "asset" : "assets"}</span>
          <div><button disabled={page <= 1} onClick={() => goToPage(page - 1)}>Previous</button><button disabled={page >= data.pagination.pages} onClick={() => goToPage(page + 1)}>Next</button></div>
        </div>
      </div>}
  </section>;
}
