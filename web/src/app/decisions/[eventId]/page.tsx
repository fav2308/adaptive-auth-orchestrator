import { notFound } from "next/navigation";

import { TraceView } from "@/components/decisions/TraceView";
import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { shortId } from "@/components/reviews/ReviewQueue";
import { PageBar } from "@/components/shell/PageBar";
import { format } from "@/i18n/messages";
import { getI18n } from "@/i18n/server";
import { attempt, getDecisionTrace, opsClient } from "@/lib/ops";
import { currentOperator } from "@/lib/session";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** One decision stage by stage, with time and cost (ADR-0045). */
export default async function TracePage({ params }: { params: Promise<{ eventId: string }> }) {
  const { eventId } = await params;
  if (!UUID.test(eventId)) notFound();
  const { locale, t } = await getI18n();
  const result = await attempt(Promise.all([currentOperator(), getDecisionTrace(eventId, opsClient())]));
  if (!result.ok) {
    if (result.kind === "http") notFound();
    return <ErrorPanel kind={result.kind} t={t} />;
  }
  const [operator, trace] = result.value;
  const group = operator.role === "finops" ? t.shell.groups.finops : t.shell.groups.operation;
  return (
    <>
      <PageBar
        crumbs={[
          { label: group },
          { label: t.nav.decisions, href: "/decisions" },
          { label: format(t.trace.title, { event: shortId(trace.event_id) }) },
        ]}
        tour={{ role: operator.role, screen: "trace" }}
        t={t}
      />
      <TraceView trace={trace} t={t} locale={locale} />
      <HelpPanel screen="trace" t={t} />
    </>
  );
}
