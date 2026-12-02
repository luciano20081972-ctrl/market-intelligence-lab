import { useQuery } from "@tanstack/react-query";
import { KeyboardEvent, useId, useState } from "react";
import { api } from "../api";
import type { Asset } from "../types";

interface AssetSearchProps {
  label: string;
  onSelect: (asset: Asset) => void;
  placeholder?: string;
  value?: string;
}

export function AssetSearch({ label, onSelect, placeholder = "Ticker or company", value = "" }: AssetSearchProps) {
  const [search, setSearch] = useState(value);
  const [active, setActive] = useState(0);
  const [open, setOpen] = useState(false);
  const inputId = useId();
  const listId = `${inputId}-options`;
  const params = new URLSearchParams({ search, page_size: "8", active: "true" });
  const query = useQuery({
    queryKey: ["asset-search", search],
    queryFn: () => api.assets(params.toString()),
    enabled: search.trim().length >= 1,
    staleTime: 30_000,
  });
  const results = query.data?.items ?? [];
  const showSuggestions = Boolean(search) && open;
  const listExpanded = showSuggestions && results.length > 0;
  function choose(asset: Asset) {
    setSearch(asset.symbol);
    setActive(0);
    setOpen(false);
    onSelect(asset);
  }
  function keyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape" && showSuggestions) {
      event.preventDefault();
      setSearch("");
      setOpen(false);
      return;
    }
    if (!listExpanded) return;
    if (event.key === "ArrowDown") {
      event.preventDefault(); setActive(index => (index + 1) % results.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault(); setActive(index => (index - 1 + results.length) % results.length);
    } else if (event.key === "Enter") {
      const selected = results[active] ?? results[0];
      if (selected) { event.preventDefault(); choose(selected); }
    }
  }
  return <div className="asset-search">
    <label htmlFor={inputId}><span>{label}</span></label>
    <input
      id={inputId} role="combobox" aria-autocomplete="list" aria-expanded={listExpanded}
      aria-controls={listExpanded ? listId : undefined}
      aria-activedescendant={listExpanded && results[active] ? `${listId}-${active}` : undefined}
      autoComplete="off" value={search} placeholder={placeholder}
      onChange={event => { setSearch(event.target.value); setActive(0); setOpen(true); }} onKeyDown={keyDown}
    />
    {showSuggestions && (query.isFetching || query.isSuccess) && <div className="asset-search-results">
      {query.isFetching ? <span className="asset-search-state" role="status">Searching catalog…</span> : null}
      {!query.isFetching && !results.length ? <span className="asset-search-state" role="status">No canonical assets found</span> : null}
      {listExpanded && <div id={listId} role="listbox" aria-label={label}>
        {results.map((asset, index) => <button
          aria-selected={index === active} className={index === active ? "active" : ""} id={`${listId}-${index}`} key={asset.id}
          onMouseDown={event => event.preventDefault()} onClick={() => choose(asset)} role="option" tabIndex={-1} type="button"
        >
          <b>{asset.symbol}</b><span>{asset.name}<small>{asset.exchange} · {asset.asset_type}</small></span><i>{asset.capability.replaceAll("_", " ")}</i>
        </button>)}
      </div>}
    </div>}
  </div>;
}
