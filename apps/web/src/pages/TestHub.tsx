import { Link } from "react-router";

export function TestHub() {
  return <section>
    <div className="page-heading"><div><p className="eyebrow">HISTORICAL VALIDATION</p><h1>Test</h1><p>Challenge a strategy with stored historical data before making a paper-trading decision.</p></div></div>
    <div className="panel-grid">
      <Link className="panel" to="/strategies"><p className="eyebrow">START</p><h2>Run a historical test</h2><p>Choose a built-in strategy, assets, dates, and explicit execution assumptions.</p></Link>
      <Link className="panel" to="/backtests"><p className="eyebrow">REVIEW</p><h2>Review past tests</h2><p>Inspect results, methodology, data provenance, and validation reports.</p></Link>
    </div>
    <p className="platform-note"><strong>Historical tests are not recommendations.</strong> Results use the selected stored data and modeled execution assumptions.</p>
  </section>;
}
