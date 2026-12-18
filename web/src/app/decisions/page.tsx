import { DecisionList } from "@/components/decisions/DecisionList";
import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { PageBar } from "@/components/shell/PageBar";
import { getI18n } from "@/i18n/server";
import { filtersFrom } from "@/lib/decision-filters";
import { attempt, getDecisions, opsClient } from "@/lib/ops";
import { currentOperator } from "@/lib/session";

export const dynamic = "force-dynamic";

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/** Analyst and FinOps: search every decision (ADR-0045). */
export default async function DecisionsPage({ searchParams }: { searchParams: SearchParams }) {
  const { locale, t } = await getI18n();
  const filters = filtersFrom(await searchParams);
  const now = new Date();
  const result = await attempt(
    Promise.all([currentOperator(), getDecisions(filters, opsClient(), now)]),
  );
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  const [operator, page] = result.value;
  const group = operator.role === "finops" ? t.shell.groups.finops : t.shell.groups.operation;
  return (
    <>
      <PageBar
        crumbs={[{ label: group }, { label: t.nav.decisions }]}
        tour={{ role: operator.role, screen: "decisions" }}
        t={t}
      />
      <DecisionList page={page} filters={filters} now={now} t={t} locale={locale} />
      <HelpPanel screen="decisions" t={t} />
    </>
  );
}
