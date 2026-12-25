import { format, type Messages } from "@/i18n/messages";

/**
 * "DEMO · <scenario>" on a decision made from the app's demo panel (ADR-0052 §3). Its text says
 * what it is, so it never relies on colour; the dashed outline only echoes the app's banner.
 */
export function DemoBadge({ scenario, t }: { scenario: string | null; t: Messages }) {
  const demo = t.decisions.demo;
  return (
    <span className="tag tag--demo" title={demo.explainer} data-testid="demo-badge">
      {scenario ? format(demo.badge, { scenario }) : demo.bare}
    </span>
  );
}

/** The origin tag of a decision row: DEMO for a scenario, "App" for the app's sensors. */
export function OriginTag({
  source,
  scenario,
  t,
}: {
  source: "device" | "scenario" | null;
  scenario: string | null;
  t: Messages;
}) {
  if (source === "scenario") return <DemoBadge scenario={scenario} t={t} />;
  if (source === "device")
    return (
      <span className="tag" title={t.decisions.appHint}>
        {t.decisions.app}
      </span>
    );
  return null;
}
