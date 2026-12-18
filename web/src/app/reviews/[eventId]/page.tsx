import { notFound, redirect } from "next/navigation";

import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { CaseView } from "@/components/reviews/CaseView";
import { shortId } from "@/components/reviews/ReviewQueue";
import { PageBar } from "@/components/shell/PageBar";
import { format } from "@/i18n/messages";
import { getI18n } from "@/i18n/server";
import { attempt, getCase, getCaseHistory, getReviewQueue, opsClient } from "@/lib/ops";
import { recordedFrom } from "@/lib/recorded";
import { currentOperator } from "@/lib/session";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Params = Promise<{ eventId: string }>;
type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/**
 * One case in manual review, beside the queue; a case already decided is no longer here
 * (404). The queue and the customer's history are context: if either fails, the case still
 * opens without it.
 */
export default async function CasePage({
  params,
  searchParams,
}: {
  params: Params;
  searchParams: SearchParams;
}) {
  const { eventId } = await params;
  if (!UUID.test(eventId)) notFound();
  const recorded = recordedFrom(await searchParams);
  const { locale, t } = await getI18n();
  const client = opsClient();
  const [result, queue, history] = await Promise.all([
    attempt(Promise.all([currentOperator(), getCase(eventId, client)])),
    attempt(getReviewQueue(client)),
    attempt(getCaseHistory(eventId, client)),
  ]);
  if (!result.ok) {
    if (result.kind !== "http") return <ErrorPanel kind={result.kind} t={t} />;
    // The next case was decided by someone else meanwhile: back to the queue, confirmation kept.
    if (recorded) redirect(`/reviews?recorded=${recorded.eventId}&late=${recorded.late ? 1 : 0}`);
    notFound();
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
        history={history.ok ? history.value : null}
        queue={queue.ok ? queue.value : null}
        recorded={recorded}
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
