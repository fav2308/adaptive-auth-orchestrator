import { notFound } from "next/navigation";

import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { CaseView } from "@/components/reviews/CaseView";
import { shortId } from "@/components/reviews/ReviewQueue";
import { PageBar } from "@/components/shell/PageBar";
import { format } from "@/i18n/messages";
import { getI18n } from "@/i18n/server";
import { attempt, getCase, opsClient } from "@/lib/ops";
import { currentOperator } from "@/lib/session";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** One case in manual review; a case already decided is no longer here (404). */
export default async function CasePage({ params }: { params: Promise<{ eventId: string }> }) {
  const { eventId } = await params;
  if (!UUID.test(eventId)) notFound();
  const { locale, t } = await getI18n();
  const result = await attempt(Promise.all([currentOperator(), getCase(eventId, opsClient())]));
  if (!result.ok) {
    if (result.kind === "http") notFound();
    return <ErrorPanel kind={result.kind} t={t} />;
  }
  const [operator, detail] = result.value;
  const keys = { opinion: crypto.randomUUID(), verdict: crypto.randomUUID() };
  return (
    <>
      <PageBar
        crumbs={[
          { label: t.shell.groups.operation },
          { label: t.nav.reviews, href: "/reviews" },
          { label: format(t.case.title, { event: shortId(detail.case.event_id) }) },
        ]}
        tour={{ role: operator.role, screen: "case" }}
        t={t}
      />
      <CaseView
        detail={detail}
        operatorId={operator.operator_id}
        now={new Date()}
        keys={keys}
        t={t}
        locale={locale}
      />
      <HelpPanel screen="case" t={t} />
    </>
  );
}
