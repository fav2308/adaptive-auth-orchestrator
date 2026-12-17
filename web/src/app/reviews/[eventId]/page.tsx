import { notFound } from "next/navigation";

import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { RoleNav } from "@/components/RoleNav";
import { CaseView } from "@/components/reviews/CaseView";
import { getI18n } from "@/i18n/server";
import { attempt, getCase, getOperator, opsClient } from "@/lib/ops";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** One case in manual review; a case already decided is no longer here (404). */
export default async function CasePage({ params }: { params: Promise<{ eventId: string }> }) {
  const { eventId } = await params;
  if (!UUID.test(eventId)) notFound();
  const { locale, t } = await getI18n();
  const client = opsClient();
  const result = await attempt(Promise.all([getOperator(client), getCase(eventId, client)]));
  if (!result.ok) {
    if (result.kind === "http") notFound();
    return <ErrorPanel kind={result.kind} t={t} />;
  }
  const [operator, detail] = result.value;
  const keys = { opinion: crypto.randomUUID(), verdict: crypto.randomUUID() };
  return (
    <>
      <RoleNav role={operator.role} current="reviews" tour="case" t={t} />
      <HelpPanel screen="case" t={t} />
      <CaseView
        detail={detail}
        operatorId={operator.operator_id}
        now={new Date()}
        keys={keys}
        t={t}
        locale={locale}
      />
    </>
  );
}
