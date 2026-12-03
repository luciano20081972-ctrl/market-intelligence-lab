import { NavLink, Outlet, useLocation } from "react-router";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "../auth";
import { DemoWarning } from "./States";

interface NavigationLink {
  to: string;
  label: string;
  description?: string;
}

interface NavigationSection {
  label: string;
  links: NavigationLink[];
}

const primarySections: NavigationSection[] = [
  { label: "Home", links: [{ to: "/", label: "Dashboard", description: "System health, data status, and next steps" }] },
  { label: "Markets & research", links: [
    { to: "/watchlists", label: "Watchlists", description: "Keep the companies and funds you follow in one place" },
    { to: "/assets", label: "Market Research", description: "Explore market history and available assets" },
    { to: "/ideas", label: "Ideas", description: "Investigate and record investment ideas" },
    { to: "/sec", label: "Company Filings & Activity", description: "Review SEC filings, ownership, and company disclosures" },
    { to: "/research/hypotheses", label: "Factor Research", description: "Test economic ideas with controlled historical experiments" },
  ] },
  { label: "Backtests", links: [
    { to: "/test", label: "Historical Test Guide" },
    { to: "/strategies", label: "Strategy Lab", description: "Choose assumptions and prepare a historical test" },
    { to: "/backtests", label: "Backtest Results", description: "Review completed historical strategy tests" },
    { to: "/optimization", label: "Strategy Optimization", description: "Compare constrained strategy configurations" },
  ] },
  { label: "Simulated portfolios", links: [
    { to: "/paper-portfolios", label: "Paper Portfolios", description: "Review simulated portfolios, orders, and performance" },
    { to: "/paper/lab", label: "Paper Portfolio Lab", description: "Build risk-reviewed simulated plans from qualified research" },
    { to: "/paper/performance", label: "Paper Performance", description: "Evaluate simulated outcomes separately from forecast quality" },
  ] },
  { label: "Data & provenance", links: [
    { to: "/data-sources", label: "Market Data", description: "See available data and when it was last refreshed" },
    { to: "/imports", label: "Import Market Data", description: "Refresh or add historical market data" },
    { to: "/providers", label: "Data Provider Status", description: "Check whether connected data providers are working" },
    { to: "/corporate-actions", label: "Corporate Actions", description: "Review splits, dividends, and symbol changes" },
    { to: "/data-quality", label: "Data Quality", description: "Review missing, stale, or conflicting records" },
    { to: "/exchange-calendar", label: "Market Events Calendar", description: "Closures and events that can affect historical results" },
  ] },
];

const advancedSections: NavigationSection[] = [
  { label: "Advanced research", links: [
    { to: "/advanced", label: "Advanced Tools Overview" },
    { to: "/world-data", label: "Official Data Sources" },
    { to: "/world-data/manifests", label: "Data History & Provenance" },
    { to: "/world-data/macro", label: "Economic Data & Revisions" },
    { to: "/world-data/energy", label: "Energy Data Pilot" },
    { to: "/economic-graph", label: "Economic Relationships" },
    { to: "/driver-profiles", label: "Company Drivers" },
    { to: "/relationship-evidence", label: "Relationship Evidence" },
    { to: "/data-relevance", label: "Data Relevance" },
    { to: "/entity-resolution", label: "Entity Matching Review" },
    { to: "/research/universe", label: "Research Universe" },
    { to: "/research/features", label: "Research Measurements" },
    { to: "/research/features/explorer", label: "Feature Matrix" },
    { to: "/research/funnel", label: "Research Funnel" },
    { to: "/research/candidates", label: "Research Candidates" },
    { to: "/research/budgets", label: "Research Limits" },
    { to: "/research/engines", label: "Research Engine Status" },
    { to: "/research/memory", label: "Research Memory" },
    { to: "/research/contradictions", label: "Research Contradictions" },
    { to: "/research/regimes", label: "Research Regime Context" },
    { to: "/research/signal-independence", label: "Signal Independence" },
    { to: "/research/factor-redundancy", label: "Factor Redundancy" },
    { to: "/research/factor-clusters", label: "Factor Clusters" },
    { to: "/research/divergence", label: "Divergence Monitor" },
    { to: "/research/information-value", label: "Information Value" },
    { to: "/research/method-reliability", label: "Research Method Reliability" },
    { to: "/research/skeptic", label: "Adversarial Review" },
    { to: "/research/skeptic/challenges", label: "Skeptic Challenges" },
    { to: "/research/scenarios", label: "Scenario Lab" },
    { to: "/research/counterfactuals", label: "Counterfactual Lab" },
    { to: "/research/confidence", label: "Research Confidence" },
    { to: "/research/dossiers", label: "Research Dossiers" },
    { to: "/research/forecasts", label: "Prospective Forecasts" },
    { to: "/research/outcomes", label: "Outcome Monitor" },
    { to: "/research/calibration", label: "Forecast Calibration" },
    { to: "/research/calibration/confidence", label: "Confidence Calibration" },
    { to: "/research/reliability", label: "Research Reliability" },
    { to: "/research/feedback", label: "Feedback Recommendations" },
    { to: "/paper/attribution", label: "Portfolio Attribution" },
  ] },
  { label: "Data operations", links: [
    { to: "/operations", label: "Operations Center" },
    { to: "/schedules", label: "Import Schedules" },
    { to: "/reconciliation", label: "Data Reconciliation" },
    { to: "/provider-comparisons", label: "Provider Comparison" },
  ] },
  { label: "Operations & settings", links: [
    { to: "/status", label: "System Status" },
    { to: "/infrastructure", label: "System Services" },
    { to: "/upstream", label: "Data Providers & Integrations" },
    { to: "/analytics", label: "Analytics Comparison" },
    { to: "/workspace", label: "Workspace Settings" },
    { to: "/profile", label: "Profile" },
    { to: "/audit", label: "Activity Log" },
    { to: "/docs", label: "Documentation" },
  ] },
];

const detailParents: Record<string, string> = {
  "/research/experiments/": "/research/hypotheses",
  "/research/lineage/": "/research/features/explorer",
  "/research/screening-runs/": "/research/funnel",
  "/research/skeptic/reviews/": "/research/skeptic/challenges",
};

function matchNavigation(pathname: string) {
  const path = Object.keys(detailParents).find(prefix => pathname.startsWith(prefix));
  const aliases: Record<string, string> = { "/explore": "/assets", "/paper-trading": "/paper-portfolios" };
  const target = (path && detailParents[path]) || aliases[pathname] || pathname;
  return [...primarySections, ...advancedSections].flatMap(section =>
    section.links
      .filter(link => target === link.to || (link.to !== "/" && target.startsWith(link.to + "/")))
      .map(link => ({ ...link, section: section.label })),
  ).sort((a, b) => b.to.length - a.to.length)[0];
}

function NavigationLinks({ section, selected }: { section: NavigationSection; selected?: string }) {
  return <div className="nav-section">
    <span className="nav-heading">{section.label}</span>
    {section.links.map(({ to, label, description }) =>
      <NavLink key={to} to={to} end title={description} className={selected === to ? "selected" : undefined}>
        {label}
      </NavLink>
    )}
  </div>;
}

export function Layout() {
  const auth = useAuth();
  const location = useLocation();
  const selected = matchNavigation(location.pathname);
  const advancedActive = advancedSections.some(section => section.links.some(link =>
    location.pathname === link.to || location.pathname.startsWith(link.to + "/"),
  ));
  const [advancedOpen, setAdvancedOpen] = useState(advancedActive);
  const [toolSearch, setToolSearch] = useState("");
  const [sessionError, setSessionError] = useState("");
  const [adminPending, setAdminPending] = useState(false);
  const summary = useRef<HTMLElement>(null);
  const search = toolSearch.trim().toLowerCase();
  const filtered = advancedSections.map(section => ({
    ...section,
    links: section.links.filter(link => link.label.toLowerCase().includes(search)),
  })).filter(section => section.links.length > 0);

  useEffect(() => setAdvancedOpen(advancedActive), [advancedActive]);
  useEffect(() => setToolSearch(""), [location.pathname]);

  async function signOut() {
    setSessionError("");
    try { await auth.signOut(); }
    catch { setSessionError("Sign-out could not be confirmed. Please retry."); }
  }

  async function toggleAdmin() {
    setSessionError("");
    setAdminPending(true);
    try { await auth.toggleAdminMode(); }
    catch { setSessionError("Administrator mode could not be updated. Please retry."); }
    finally { setAdminPending(false); }
  }

  return <div className="app-shell">
    <a className="skip-link" href="#main-content" onClick={event => {
      event.preventDefault();
      document.getElementById("main-content")?.focus();
    }}>Skip to content</a>
    <aside className="sidebar">
      <div className="brand">
        <picture>
          <source media="(max-width: 600px)" srcSet="/assets/branding/market-intelligence-lab-app-icon-256.png" />
          <img className="brand-logo" src="/assets/branding/market-intelligence-lab-logo-512.webp" alt="Market Intelligence Lab" width="40" height="40" />
        </picture>
        <div>Market Intelligence Lab<small>Research workbench</small></div>
      </div>
      <nav aria-label="Primary navigation">
        <div className="nav-primary">
          {primarySections.map(section => <NavigationLinks key={section.label} section={section} selected={selected?.to} />)}
        </div>
        <details className="advanced-nav" open={advancedOpen} onToggle={event => setAdvancedOpen(event.currentTarget.open)}
          onKeyDown={event => {
            if (event.key === "Escape" && event.currentTarget.open) {
              event.preventDefault();
              setAdvancedOpen(false);
              summary.current?.focus();
            }
          }}>
          <summary ref={summary}>More &amp; administration</summary>
          <div className="advanced-tools">
            <label className="tool-search"><span>Find a tool</span>
              <input type="search" value={toolSearch} onChange={event => setToolSearch(event.target.value)} />
            </label>
            {filtered.length === 0 && <p role="status">No tools match your search.</p>}
            {filtered.map(section => <NavigationLinks key={section.label} section={section} selected={selected?.to} />)}
          </div>
        </details>
      </nav>
      <div className="sidebar-foot">Private research environment</div>
    </aside>
    <div className="main-column">
      <header className="topbar">
        <div className="route-context">
          <span>{selected?.section ?? "Workspace"}</span>
          <b>{selected?.label ?? "Research workspace"}</b>
        </div>
        <div className="workspace-controls">
          <div className="workspace-mode">Simulation only{auth.workspace?.role && ` · ${auth.workspace.role}`}</div>
          <select aria-label="Workspace" value={auth.workspace?.id ?? ""} onChange={event => auth.switchWorkspace(event.target.value)}>
            {auth.workspaces.map(workspace => <option key={workspace.id} value={workspace.id}>{workspace.name}</option>)}
          </select>
          {auth.user?.provider === "tailscale" ? <button type="button" className="owner-admin-toggle"
            aria-pressed={auth.adminMode}
            aria-disabled={adminPending} onClick={() => { if (!adminPending) void toggleAdmin(); }}>
            Administrator mode <small aria-hidden="true">{auth.adminMode ? "On" : "Off"}</small>
          </button> : <button onClick={() => void signOut()}>Sign out</button>}
        </div>
      </header>
      <main id="main-content" tabIndex={-1}>
        {sessionError && <p className="shell-error" role="alert">{sessionError}</p>}
        <DemoWarning />
        <Outlet />
      </main>
    </div>
  </div>;
}
