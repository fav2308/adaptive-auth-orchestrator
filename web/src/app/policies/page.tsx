import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { PolicyViewer } from "@/components/policies/PolicyViewer";
import { PageBar } from "@/components/shell/PageBar";
import { getI18n } from "@/i18n/server";
import { attempt, getPolicies, opsClient } from "@/lib/ops";
import { currentOperator } from "@/lib/session";

export const dynamic = "force-dynamic";

/** Analyst and FinOps: the policies in force, read-only (ADR-0048). */
export default async function PoliciesPage() {
  const { locale, t } = await getI18n();
  const result = await attempt(
    Promise.all([currentOperator(), getPolicies(opsClient())]),
  );
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  const [operator, overview] = result.value;
  const group =
    operator.role === "finops"
      ? t.shell.groups.finops
      : t.shell.groups.operation;
  return (
    <>
      <PageBar
        crumbs={[{ label: group }, { label: t.nav.policies }]}
        tour={{ role: operator.role, screen: "policies" }}
        t={t}
      />
      <PolicyViewer overview={overview} t={t} locale={locale} />
      <HelpPanel screen="policies" t={t} />
    </>
  );
}
