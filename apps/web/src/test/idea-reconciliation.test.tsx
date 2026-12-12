import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../api";
import { IdeaDetail, Ideas } from "../pages/Ideas";
import { SimulatedOrderTicket } from "../pages/SimulatedOrderTicket";
import type { IdeaHistory, InvestorIdea, PaperPortfolio } from "../types";
import { renderPage } from "./render";

vi.mock("../api", () => ({ api: {
  ideas: vi.fn(), idea: vi.fn(), createIdea: vi.fn(), updateIdea: vi.fn(), ideaHistory: vi.fn(),
  paperPortfolio: vi.fn(), paperPortfolios: vi.fn(), previewOrder: vi.fn(), submitOrder: vi.fn(),
} }));

const mocked = vi.mocked(api);
const idea: InvestorIdea = {
  id: "idea-1", title: "Reconciled idea", thesis: "Stored fixture thesis", asset_id: "asset-1",
  asset_symbol: "AAPL", asset_name: "Apple Inc.", hypothesis_id: null, supporting_reasoning: null,
  risks: null, invalidation_condition: "Evidence no longer supports the thesis", horizon: "SWING",
  lifecycle: "DECIDED", decision: "TRADE", decided_at: "2025-06-18T21:00:00Z",
  created_at: "2025-06-18T21:00:00Z", updated_at: "2025-06-18T21:00:00Z",
};
const portfolio: PaperPortfolio = {
  id: "portfolio-1", name: "Case portfolio", currency: "USD", starting_cash: "100000",
  cash_balance: "100000", portfolio_value: "100000", realized_pnl: "0", unrealized_pnl: "0",
  exposure: "0", status: "active", positions: [], open_order_count: 0,
  created_at: "2025-06-18T21:00:00Z", updated_at: "2025-06-18T21:00:00Z", warning: "Simulation only",
};
const history: IdeaHistory = {
  decisions: [{ id: "decision-1", decision: "TRADE", recorded_at: idea.created_at, decision_context: {} }],
  evidence: [{ id: "link-1", evidence_id: "evidence-1", relationship: "SUPPORTING", created_at: idea.created_at }],
  backtest_ids: ["backtest-1"], paper_order_ids: [], paper_outcomes: [],
};

beforeEach(() => {
  vi.resetAllMocks();
  mocked.ideas.mockResolvedValue([idea]);
  mocked.idea.mockResolvedValue(idea);
  mocked.ideaHistory.mockResolvedValue(history);
  mocked.paperPortfolio.mockResolvedValue(portfolio);
  mocked.paperPortfolios.mockResolvedValue([portfolio]);
});

it("creates an idea for the canonical asset and displays a recoverable save error", async () => {
  const user = userEvent.setup();
  mocked.createIdea.mockRejectedValueOnce(new Error("Fixture unavailable")).mockResolvedValueOnce(idea);
  renderPage(<Ideas />, "/ideas?asset_id=asset-1&symbol=AAPL", "/ideas");
  await screen.findByRole("heading", { name: "Create an idea for AAPL" });
  await user.type(screen.getByLabelText("Title"), "Reconciled idea");
  await user.type(screen.getByLabelText("Thesis"), "Stored fixture thesis");
  await user.click(screen.getByRole("button", { name: "Save idea" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Fixture unavailable");
  await user.click(screen.getByRole("button", { name: "Save idea" }));
  expect(await screen.findByRole("link", { name: "Open idea" })).toHaveAttribute("href", "/ideas/idea-1");
  expect(mocked.createIdea).toHaveBeenLastCalledWith(expect.objectContaining({ asset_id: "asset-1" }), expect.anything());
});

it("retains evidence and backtest links after recording a NO_TRADE decision", async () => {
  const user = userEvent.setup();
  mocked.updateIdea.mockImplementation(async () => {
    const updated: InvestorIdea = { ...idea, decision: "NO_TRADE" };
    mocked.idea.mockResolvedValue(updated);
    return updated;
  });
  renderPage(<IdeaDetail />, "/ideas/idea-1", "/ideas/:id");
  expect(await screen.findByRole("link", { name: "Prepare paper trade" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Open historical test" })).toHaveAttribute("href", "/backtests/backtest-1");
  expect(screen.getByText(/supporting evidence/)).toBeVisible();
  await user.selectOptions(screen.getByLabelText("Decision"), "NO_TRADE");
  await user.click(screen.getByRole("button", { name: "Save decision record" }));
  expect(await screen.findByText("NO_TRADE is a valid completed decision.")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Prepare paper trade" })).toBeNull();
});

it("requires a fresh preview for the exact linked order and selected portfolio", async () => {
  const user = userEvent.setup();
  mocked.previewOrder.mockResolvedValue({
    outcome: "would_fill", estimated_price: "200", estimated_value: "2000", estimated_fees: "1",
    rejection_reasons: [], source_price_bar_id: "fixture-bar", assumptions: {}, is_triggered: false,
  });
  renderPage(<SimulatedOrderTicket />, "/paper-portfolios/portfolio-1/order?idea_id=idea-1", "/paper-portfolios/:id/order");
  const submit = await screen.findByRole("button", { name: "Submit simulated order" });
  expect(submit).toBeDisabled();
  const preview = screen.getByRole("button", { name: "Preview risk checks" });
  await user.click(preview);
  expect(await screen.findByRole("heading", { name: "Review simulated order" })).toBeVisible();
  expect(submit).toBeEnabled();
  const quantity = screen.getByLabelText("Order quantity");
  await user.clear(quantity);
  await user.type(quantity, "1");
  expect(submit).toBeDisabled();
  await user.click(preview);
  await screen.findByRole("heading", { name: "Review simulated order" });
  await user.click(submit);
  expect(mocked.submitOrder).toHaveBeenCalledTimes(1);
  expect(mocked.submitOrder).toHaveBeenCalledWith("portfolio-1",
    expect.objectContaining({ symbol: "AAPL", originating_decision_id: "decision-1", quantity: "1" }));
});

it("blocks preparation when the latest decision is NO_TRADE even if trade history exists", async () => {
  mocked.idea.mockResolvedValue({ ...idea, decision: "NO_TRADE" });
  renderPage(<SimulatedOrderTicket />, "/paper-portfolios/portfolio-1/order?idea_id=idea-1", "/paper-portfolios/:id/order");
  expect(await screen.findByRole("heading", { name: "Paper order preparation unavailable" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Submit simulated order" })).toBeNull();
  expect(mocked.previewOrder).not.toHaveBeenCalled();
});

it("saves all case references with an explicit no-action decision", async () => {
  const user = userEvent.setup();
  mocked.updateIdea.mockResolvedValue({ ...idea, decision: "NO_TRADE" });
  renderPage(<IdeaDetail />, "/ideas/idea-1", "/ideas/:id");
  await user.click(await screen.findByLabelText("Include linked investment case"));
  await user.selectOptions(screen.getByLabelText("Decision"), "NO_TRADE");
  await user.type(screen.getByLabelText("Supporting reasoning"), "Synthetic baseline");
  await user.type(screen.getByLabelText("Risks or counter-evidence"), "One market path");
  await user.type(screen.getByLabelText("Research cutoff (UTC)"), "2025-06-20T12:00");
  await user.type(screen.getByLabelText(/Observation ID from/), "observation-1");
  await user.selectOptions(screen.getByLabelText("Linked evidence"), "evidence-1");
  await user.selectOptions(screen.getByLabelText("Historical test"), "backtest-1");
  await screen.findByRole("option", { name: "Case portfolio" });
  await user.selectOptions(screen.getByLabelText("Paper portfolio"), "portfolio-1");
  await user.type(screen.getByLabelText("Conclusion"), "Leave simulated allocation unchanged");
  await user.click(screen.getByRole("button", { name: "Save decision record" }));
  expect(mocked.updateIdea).toHaveBeenCalledWith("idea-1", expect.objectContaining({
    decision: "NO_TRADE",
    linked_case: {
      cutoff: "2025-06-20T12:00:00.000Z",
      observation_id: "observation-1",
      evidence_id: "evidence-1",
      backtest_id: "backtest-1",
      portfolio_id: "portfolio-1",
      conclusion: "Leave simulated allocation unchanged",
    },
  }));
});
