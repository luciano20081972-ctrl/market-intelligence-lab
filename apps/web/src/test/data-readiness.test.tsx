import { screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { api } from "../api";
import { WorldDataSourceDetail } from "../pages/WorldDataSourceDetail";
import { WorldDataSources } from "../pages/WorldDataSources";
import type { WorldDataSourceHealth } from "../types";
import { renderPage } from "./render";

vi.mock("../api", () => ({
  api: { worldDataSources: vi.fn(), worldDataSourceHealth: vi.fn() },
}));
const mocked = vi.mocked(api);
const fixture: WorldDataSourceHealth = {
  id: "sec.submissions", provider: "sec", title: "SEC company submissions",
  transport: "https-json", official_url: "https://data.sec.gov/submissions/",
  expected_frequency: "daily", license: "SEC-ACCESS-AND-FILING-RIGHTS-REVIEW",
  temporal_mode: "accepted-at", configured: true, fixture_verified: true,
  live_verified: false, freshness: "stale-retrieval", retrieval_review_days: 2,
  last_retrieval: "2026-01-05T12:00:00Z", latest_manifest_id: "fixture-manifest",
  coverage_start: null, coverage_end: "2025-01-05T12:00:00Z",
  record_count: 3, accepted_count: 2, rejected_count: 1,
};

it("separates fixture-tested parsers from registered-only sources", async () => {
  mocked.worldDataSources.mockResolvedValue([
    fixture, { ...fixture, id: "sec.bulk", title: "SEC bulk archives", fixture_verified: false },
  ]);
  renderPage(<WorldDataSources />);
  expect(await screen.findByText("Parser fixture-tested")).toBeInTheDocument();
  expect(screen.getByText("Registered only")).toBeInTheDocument();
});

it("shows overdue retrieval and coverage without claiming live evidence", async () => {
  mocked.worldDataSourceHealth.mockResolvedValue(fixture);
  renderPage(<WorldDataSourceDetail />, "/world-data/sources/sec.submissions", "/world-data/sources/:id");
  expect(await screen.findByText("Retrieval overdue")).toBeInTheDocument();
  expect(screen.getByText("Unverified")).toBeInTheDocument();
  expect(screen.getByText("Unavailable")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "View import manifest" })).toHaveAttribute(
    "href", "/world-data/manifests/fixture-manifest",
  );
});

it("renders missing data without suggesting zero accepted observations were imported", async () => {
  mocked.worldDataSourceHealth.mockResolvedValue({
    ...fixture, freshness: "never-imported", last_retrieval: null,
    coverage_end: null, latest_manifest_id: null, accepted_count: 0, rejected_count: 0, record_count: 0,
  });
  renderPage(<WorldDataSourceDetail />, "/world-data/sources/sec.submissions", "/world-data/sources/:id");
  expect(await screen.findByText("No stored import")).toBeInTheDocument();
  expect(screen.queryByText("Accepted records")).toBeNull();
  expect(screen.queryByRole("link", { name: "View import manifest" })).toBeNull();
});
