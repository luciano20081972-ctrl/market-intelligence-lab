export function LoadingState({ label = "Loading workspace" }: { label?: string }) {
  return <div className="state-card" role="status"><span className="spinner" aria-hidden="true" />{label}…</div>;
}

export function ErrorState({ error, retry }: { error: Error; retry?: () => void }) {
  return <div className="state-card error" role="alert">
    <strong>Unable to load data</strong>
    <span>{error.message}</span>
    {retry && <button type="button" onClick={retry}>Try again</button>}
  </div>;
}

export function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="state-card"><strong>{title}</strong><span>{detail}</span></div>;
}

export function DemoWarning() {
  return <div className="demo-warning" role="note"><span aria-hidden="true">DEMO</span>Synthetic demonstration data — not live market data.</div>;
}
