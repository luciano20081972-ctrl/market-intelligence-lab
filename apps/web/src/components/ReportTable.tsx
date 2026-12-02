import type { ReactNode } from "react";

export function ReportTable({ label, children }: { label: string; children: ReactNode }) {
  return <div className="table-card">
    <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>
      <table><caption className="sr-only">{label}</caption>{children}</table>
    </div>
  </div>;
}
