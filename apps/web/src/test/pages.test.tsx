import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import { Layout } from "../components/Layout";
import { AssetDetail } from "../pages/AssetDetail";
import { AssetExplorer } from "../pages/AssetExplorer";
import { Overview } from "../pages/Overview";
import { Watchlists } from "../pages/Watchlists";
import { asset, bar, systemInfo, watchlist } from "./fixtures";
import { renderPage } from "./render";

vi.mock("../api", () => ({ api: {
  health: vi.fn(), systemInfo: vi.fn(), marketFoundation: vi.fn(), operationsCenter: vi.fn(), dataSources: vi.fn(), assets: vi.fn(), asset: vi.fn(),
  prices: vi.fn(), watchlists: vi.fn(), createWatchlist: vi.fn(), renameWatchlist: vi.fn(),
  deleteWatchlist: vi.fn(), addAsset: vi.fn(), removeAsset: vi.fn(),
}}));

vi.mock("../auth", () => ({
  useAuth: () => ({
    workspace: { id: "legacy", name: "Research workspace", role: "owner" },
    workspaces: [{ id: "legacy", name: "Research workspace", role: "owner" }],
    switchWorkspace: vi.fn(),
    signOut: vi.fn(),
  }),
}));

const mocked = vi.mocked(api);

beforeEach(() => {
  vi.clearAllMocks();
  mocked.health.mockResolvedValue({ status: "healthy", database: "healthy", version: "0.14.1" });
  mocked.systemInfo.mockResolvedValue(systemInfo);
  mocked.marketFoundation.mockResolvedValue({ catalog_securities: 9, historical_assets: 0, real_price_bars: 0, realtime_active: 0, operating_mode: "ECONOMY", automatic_refresh: "ACTIVE", real_market_status: "NOT_CONFIGURED", message: "REAL MARKET DATA NOT CONFIGURED" });
  mocked.dataSources.mockResolvedValue([]);
  mocked.operationsCenter.mockResolvedValue({ overall: "ready", categories: {}, open_alerts: 0, stale_datasets: 0, maintenance: { enabled: false, reason: null }, latest_backup: null });
  mocked.watchlists.mockResolvedValue([]);
  mocked.assets.mockResolvedValue({ items: [], pagination: { page: 1, page_size: 10, total: 0, pages: 0 } });
  mocked.asset.mockResolvedValue(asset);
  mocked.prices.mockResolvedValue({ symbol: "AAPL", items: [bar], pagination: { page: 1, page_size: 120, total: 1, pages: 1 } });
});

describe("application states", () => {
  it("renders the application navigation and warning", () => {
    renderPage(<Layout />);
    expect(screen.getByText("Market Intelligence Lab")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Market Intelligence Lab" })).toHaveAttribute(
      "src", "/assets/branding/market-intelligence-lab-logo-512.webp"
    );
    expect(screen.getByRole("link", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Market Research" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Strategy Optimization" })).toBeInTheDocument();
    expect(screen.getByText("More & administration")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Activity Log" })).toBeInTheDocument();
    expect(screen.getByText("Synthetic demonstration data — not live market data.")).toBeInTheDocument();
  });

  it("shows a loading state", () => {
    mocked.systemInfo.mockReturnValue(new Promise(() => {}));
    renderPage(<Overview />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading your dashboard");
  });

  it("shows system readiness, beginner next steps, and workflow shortcuts", async () => {
    renderPage(<Overview />);
    expect(await screen.findByRole("heading", { name: "Research dashboard" })).toBeInTheDocument();
    expect(await screen.findByText("System ready")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Getting started" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /View Watchlists/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Test a Strategy/ })).toBeInTheDocument();
    expect(screen.getByText(/does not automatically place real-money trades/)).toBeInTheDocument();
  });

  it("shows an API error state", async () => {
    mocked.systemInfo.mockRejectedValue(new Error("API offline"));
    renderPage(<Overview />);
    expect(await screen.findByRole("alert")).toHaveTextContent("API offline");
  });

  it("retries an unsuccessful asset query and restores an empty result", async () => {
    mocked.assets.mockRejectedValueOnce(new Error("Network unavailable"));
    renderPage(<AssetExplorer />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Network unavailable");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No matching assets")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("preserves a bookmarked asset query and can reset the filters", async () => {
    renderPage(<AssetExplorer />, "/assets?search=MSFT&status=all&sort=name&page=2");
    expect(screen.getByRole("searchbox", { name: "Search assets" })).toHaveValue("MSFT");
    await waitFor(() => expect(mocked.assets).toHaveBeenCalledWith("page=2&page_size=10&sort_by=name&search=MSFT"));
    await userEvent.click(screen.getByRole("button", { name: "Reset filters" }));
    await waitFor(() => expect(mocked.assets).toHaveBeenCalledWith("page=1&page_size=10&sort_by=symbol&active=true"));
  });

  it("shows an empty asset state", async () => {
    renderPage(<AssetExplorer />);
    expect(await screen.findByText("No matching assets")).toBeInTheDocument();
  });
});

describe("watchlist workflow", () => {
  it("submits the watchlist creation form", async () => {
    mocked.createWatchlist.mockResolvedValue(watchlist);
    renderPage(<Watchlists />);
    await screen.findByText("No watchlists yet");
    await userEvent.type(screen.getByLabelText("New watchlist name"), "Core");
    await userEvent.click(screen.getByRole("button", { name: "Create watchlist" }));
    await waitFor(() => expect(mocked.createWatchlist.mock.calls[0]?.[0]).toBe("Core"));
  });

  it("adds an asset to a watchlist", async () => {
    mocked.watchlists.mockResolvedValue([watchlist]);
    mocked.assets.mockResolvedValue({ items: [asset], pagination: { page: 1, page_size: 8, total: 1, pages: 1 } });
    mocked.addAsset.mockResolvedValue({ ...watchlist, assets: [{ symbol: "AAPL", name: "Apple Inc.", added_at: bar.event_time, latest_price: bar.close, latest_price_time: bar.event_time, is_demonstration_data: true, daily_move_pct: "1.0", freshness: "DEMO", source: "synthetic", feed: "DEMO", capability: "HISTORICAL_AVAILABLE" }] });
    renderPage(<Watchlists />);
    const input = await screen.findByLabelText("Add asset to Core");
    await userEvent.type(input, "aapl");
    await userEvent.click(await screen.findByRole("option", { name: /AAPL/ }));
    await waitFor(() => expect(mocked.addAsset).toHaveBeenCalledWith("watch-1", "asset-1"));
  });
});

it("renders asset detail, price, chart labels, and provenance", async () => {
  renderPage(<AssetDetail />, "/assets/AAPL");
  expect(await screen.findByRole("heading", { name: "AAPL" })).toBeInTheDocument();
  expect(screen.getByText("$201.25")).toBeInTheDocument();
  expect(screen.getAllByText("Deterministic Synthetic Demonstration Provider")).toHaveLength(2);
  expect(screen.getByText("Synthetic demonstration")).toBeInTheDocument();
});
