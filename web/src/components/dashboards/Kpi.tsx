import type { ReactNode } from "react";

/** One figure of a `<dl className="kpis">`, with an optional note and tone. */
export function Kpi({
  label,
  note,
  tone,
  children,
}: {
  label: string;
  note?: ReactNode;
  tone?: "accent" | "warning" | "danger" | "ai";
  children: ReactNode;
}) {
  return (
    <div className={tone ? `kpi kpi--${tone}` : "kpi"}>
      <dt>{label}</dt>
      <dd>{children}</dd>
      {note && <dd className="kpi__note muted">{note}</dd>}
    </div>
  );
}
