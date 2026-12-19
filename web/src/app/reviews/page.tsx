import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { ReviewQueue } from "@/components/reviews/ReviewQueue";
import { PageBar } from "@/components/shell/PageBar";
import { getI18n } from "@/i18n/server";
import { attempt, getReviewQueue, opsClient } from "@/lib/ops";
import { currentOperator } from "@/lib/session";

export const dynamic = "force-dynamic";

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Analyst: the cases in manual review (role `analyst`; others get 403 from the API). */
export default async function ReviewsPage({ searchParams }: { searchParams: SearchParams }) {
  const { locale, t } = await getI18n();
  const { recorded, late } = await searchParams;
  const result = await attempt(Promise.all([currentOperator(), getReviewQueue(opsClient())]));
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  const [operator, cases] = result.value;
  const confirmation =
    typeof recorded === "string" && UUID.test(recorded)
      ? { eventId: recorded, late: late === "1" }
      : null;
  return (
    <>
      <PageBar
        crumbs={[{ label: t.shell.groups.operation }, { label: t.nav.reviews }]}
        tour={{ role: operator.role, screen: "reviews" }}
        t={t}
      />
      <ReviewQueue cases={cases} now={new Date()} recorded={confirmation} t={t} locale={locale} />
      <HelpPanel screen="reviews" t={t} />
    </>
  );
}
