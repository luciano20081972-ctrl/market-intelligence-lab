import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import { metricText } from "../marketPresentation";
import { DataSources } from "../pages/DataSources";
import { SystemStatus } from "../pages/SystemStatus";
import { UserProfile } from "../pages/UserProfile";
import { WorkspaceSettings } from "../pages/WorkspaceSettings";
import { systemInfo } from "./fixtures";
import { renderPage } from "./render";

vi.mock("../api", () => ({ api: {
  health: vi.fn(),
  systemInfo: vi.fn(),
  dataSources: vi.fn(),
  workspaceMembers: vi.fn(),
  inviteMember: vi.fn(),
  updateCurrentUser: vi.fn(),
} }));
const auth = vi.hoisted(() => ({
  user: { provider: "native", email: "", email_verified: false, display_name: "Fixture owner" },
  workspace: { id: "test-workspace", name: "Fixture workspace", role: "viewer" },
}));
vi.mock("../auth", () => ({ useAuth: () => auth }));

const mocked = vi.mocked(api);

beforeEach(() => {
  vi.resetAllMocks();
  auth.workspace.role = "viewer";
});

describe("release presentation boundaries", () => {
  it("keeps missing and invalid performance metrics separate from a real zero", () => {
    for (const value of [undefined, null, "", " ", "bad", Infinity]) {
      expect(metricText(value, true)).toBe("Unavailable");
    }
    expect(metricText("0", true)).toBe("0.00%");
    expect(metricText(-0.024, true)).toBe("-2.40%");
    expect(metricText(1.3)).toBe("1.30");
  });

  it("does not report healthy service while the database is degraded", async () => {
    mocked.health.mockResolvedValue({ status: "healthy", database: "degraded", version: "0.15.0" });
    mocked.systemInfo.mockResolvedValue({ ...systemInfo, database_health: "degraded" });
    renderPage(<SystemStatus />);
    expect(await screen.findByText("System needs attention")).toBeInTheDocument();
    expect(screen.queryByText("API and database healthy")).not.toBeInTheDocument();
  });

  it("shows synthetic source identity, stale data and missing retrieval separately", async () => {
    mocked.dataSources.mockResolvedValue([{
      id: "fixture-source", name: "Synthetic fixture provider", provider_type: "synthetic",
      is_enabled: true, health: "unknown", stored_records: 0, last_successful_retrieval: null,
      freshness_status: "STALE", license_notes: "Demonstration fixture",
    }]);
    renderPage(<DataSources />);
    expect(await screen.findByText("Synthetic demonstration")).toBeInTheDocument();
    expect(screen.getByText("No successful retrieval recorded")).toBeInTheDocument();
    expect(screen.getByText("stale", { exact: true })).toBeInTheDocument();
  });

  it("keeps workspace invitations unavailable to viewers", async () => {
    mocked.workspaceMembers.mockResolvedValue([{ id: "member-1", email: "fixture@example.invalid", role: "viewer" }]);
    renderPage(<WorkspaceSettings />);
    expect(await screen.findByRole("table", { name: "Workspace members" })).toBeInTheDocument();
    expect(screen.getByText("Member management requires administrator permission.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Invite member" })).not.toBeInTheDocument();
    expect(mocked.inviteMember).not.toHaveBeenCalled();
  });

  it("reports a rejected profile save without showing it as saved", async () => {
    mocked.updateCurrentUser.mockRejectedValue(new Error("Fixture profile unavailable"));
    renderPage(<UserProfile />);
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Fixture profile unavailable");
    expect(screen.queryByText("Profile saved.")).not.toBeInTheDocument();
  });

  it("shows a healthy result only from a healthy API and database", async () => {
    mocked.health.mockResolvedValue({ status: "healthy", database: "healthy", version: "0.15.0" });
    mocked.systemInfo.mockResolvedValue({ ...systemInfo, database_health: "healthy" });
    renderPage(<SystemStatus />);
    expect(await screen.findByRole("status")).toHaveTextContent(/Checking system health|API and database healthy/);
    expect(await screen.findByText("API and database healthy")).toBeInTheDocument();
  });

  it("allows an authorized invitation and confirms the recorded workspace", async () => {
    auth.workspace.role = "owner";
    mocked.workspaceMembers.mockResolvedValue([]);
    mocked.inviteMember.mockResolvedValue({ id: "fixture-invitation" });
    renderPage(<WorkspaceSettings />);
    expect(await screen.findByText("No member records")).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Email" }), "invite@example.invalid");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Role" }), "viewer");
    await userEvent.click(screen.getByRole("button", { name: "Invite member" }));
    expect(await screen.findByText("Invitation recorded.")).toBeInTheDocument();
    expect(mocked.inviteMember).toHaveBeenCalledWith("test-workspace", "invite@example.invalid", "viewer");
  });

  it("retries unavailable source metadata and distinguishes an empty result", async () => {
    mocked.dataSources.mockRejectedValueOnce(new Error("Source transport unavailable")).mockResolvedValue([]);
    renderPage(<DataSources />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Source transport unavailable");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No data providers")).toBeInTheDocument();
  });
});
