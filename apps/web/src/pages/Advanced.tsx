import { Link } from "react-router";

interface AdvancedGroup {
  title: string;
  detail: string;
  links: Array<[string, string]>;
}

const groups: AdvancedGroup[] = [
  { title: "Data and providers", detail: "Imports, sources, provider health, quality, corporate actions, and calendars.", links: [["/data-sources", "Market data"], ["/imports", "Import jobs"], ["/providers", "Providers"], ["/data-quality", "Data quality"]] },
  { title: "Research methods", detail: "Deep research evidence, graph tools, experiments, and methodology diagnostics.", links: [["/research/universe", "Research universe"], ["/economic-graph", "Economic relationships"], ["/research/hypotheses", "Hypotheses"], ["/research/skeptic", "Adversarial review"]] },
  { title: "Operations", detail: "Worker queues, schedules, reconciliation, service status, and infrastructure diagnostics.", links: [["/operations", "Operations center"], ["/schedules", "Import schedules"], ["/reconciliation", "Reconciliation"], ["/status", "System status"]] },
  { title: "Workspace", detail: "Workspace settings, profile, audit history, documentation, and integration governance.", links: [["/workspace", "Workspace settings"], ["/profile", "Profile"], ["/audit", "Activity log"], ["/docs", "Documentation"]] },
];

export function Advanced() {
  return <section>
    <div className="page-heading"><div><p className="eyebrow">TECHNICAL WORKSPACE</p><h1>Advanced</h1><p>Detailed research, data, operations, and administration tools remain available here without interrupting normal investor workflows.</p></div></div>
    <div className="panel-grid">{groups.map(group => <article className="panel" key={group.title}><h2>{group.title}</h2><p>{group.detail}</p><div className="page-links">{group.links.map(([to, label]) => <Link key={to} to={to}>{label}</Link>)}</div></article>)}</div>
  </section>;
}
