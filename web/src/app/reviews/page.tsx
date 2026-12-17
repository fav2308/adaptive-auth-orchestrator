import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { RoleNav } from "@/components/RoleNav";
import { ReviewQueue } from "@/components/reviews/ReviewQueue";
import { getI18n } from "@/i18n/server";
import { attempt, getOperator, getReviewQueue, opsClient } from "@/lib/ops";

export const dynamic = "force-dynamic";

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Analyst: the cases in manual review (role `analyst`; others get 403 from the API). */
export default async function ReviewsPage({ searchParams }: { searchParams: SearchParams }) {
  const { locale, t } = await getI18n();
  const { recorded, late } = await searchParams;
  const client = opsClient();
  const result = await attempt(Promise.all([getOperator(client), getReviewQueue(client)]));
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  const [operator, cases] = result.value;
  const confirmation =
    typeof recorded === "string" && UUID.test(recorded)
      ? { eventId: recorded, late: late === "1" }
      : null;
  return (
    <>
      <RoleNav role={operator.role} current="reviews" tour="reviews" t={t} />
      <HelpPanel screen="reviews" t={t} />
      <ReviewQueue cases={cases} now={new Date()} recorded={confirmation} t={t} locale={locale} />
    </>
  );
}
