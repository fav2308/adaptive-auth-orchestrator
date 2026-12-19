import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { RoleNav } from "@/components/RoleNav";
import { ShowbackView } from "@/components/ShowbackView";
import { getI18n } from "@/i18n/server";
import { attempt, getLlmCosts, getOperator, getShowback, opsClient } from "@/lib/ops";
import { currentPeriod, isPeriod } from "@/lib/period";

export const dynamic = "force-dynamic";

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/** FinOps: spend of every cost center in a month (role `finops`; others get 403 from the API). */
export default async function ShowbackPage({ searchParams }: { searchParams: SearchParams }) {
  const { locale, t } = await getI18n();
  const { period } = await searchParams;
  const client = opsClient();
  const result = await attempt(
    Promise.all([
      getOperator(client),
      getShowback(isPeriod(period) ? period : undefined, client),
      getLlmCosts(client),
    ]),
  );
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  const [operator, data, llm] = result.value;
  return (
    <>
      <RoleNav role={operator.role} current="showback" tour="showback" t={t} />
      <HelpPanel screen="showback" t={t} />
      <ShowbackView data={data} llm={llm} currentPeriod={currentPeriod()} t={t} locale={locale} />
    </>
  );
}
