import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { PageBar } from "@/components/shell/PageBar";
import { ShowbackView } from "@/components/ShowbackView";
import { getI18n } from "@/i18n/server";
import {
  attempt,
  getCostExplorer,
  getLlmCosts,
  getShowback,
  opsClient,
} from "@/lib/ops";
import { currentPeriod, isPeriod } from "@/lib/period";
import { currentOperator } from "@/lib/session";

export const dynamic = "force-dynamic";

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/** FinOps: spend of every cost center in a month (role `finops`; others get 403 from the API). */
export default async function ShowbackPage({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const { locale, t } = await getI18n();
  const { period } = await searchParams;
  const client = opsClient();
  const month = isPeriod(period) ? period : undefined;
  // The explorer is extra: if it fails, the showback still shows (and says so).
  const [result, costs] = await Promise.all([
    attempt(
      Promise.all([
        currentOperator(),
        getShowback(month, client),
        getLlmCosts(client),
      ]),
    ),
    attempt(getCostExplorer(month, client)),
  ]);
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  const [operator, data, llm] = result.value;
  return (
    <>
      <PageBar
        crumbs={[{ label: t.shell.groups.finops }, { label: t.nav.showback }]}
        tour={{ role: operator.role, screen: "showback" }}
        t={t}
      />
      <ShowbackView
        data={data}
        llm={llm}
        costs={costs.ok ? costs.value : null}
        currentPeriod={currentPeriod()}
        t={t}
        locale={locale}
      />
      <HelpPanel screen="showback" t={t} />
    </>
  );
}
