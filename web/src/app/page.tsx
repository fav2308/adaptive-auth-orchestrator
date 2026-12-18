import { AnalystDashboard } from "@/components/dashboards/AnalystDashboard";
import { FinopsDashboard } from "@/components/dashboards/FinopsDashboard";
import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { RoleHome } from "@/components/RoleHome";
import { PageBar } from "@/components/shell/PageBar";
import type { Locale, Messages } from "@/i18n/messages";
import { getI18n } from "@/i18n/server";
import {
  attempt,
  getAnalystOverview,
  getFinopsOverview,
  getReviewQueue,
  getShowback,
  type OperatorView,
} from "@/lib/ops";
import { currentOperator } from "@/lib/session";

// Every request asks the API who the key belongs to: no caching of operator data.
export const dynamic = "force-dynamic";

/** The overview of the operator's role (ADR-0046); its own error never hides the shortcuts. */
async function Dashboard({
  operator,
  t,
  locale,
}: {
  operator: OperatorView;
  t: Messages;
  locale: Locale;
}) {
  if (operator.role === "analyst") {
    const [overview, queue] = await Promise.all([
      attempt(getAnalystOverview()),
      attempt(getReviewQueue()),
    ]);
    if (!overview.ok) return <ErrorPanel kind={overview.kind} t={t} />;
    return (
      <AnalystDashboard
        overview={overview.value}
        queue={queue.ok ? queue.value : null}
        now={new Date()}
        t={t}
        locale={locale}
      />
    );
  }
  const [overview, showback] = await Promise.all([
    attempt(getFinopsOverview(undefined)),
    attempt(getShowback(undefined)),
  ]);
  if (!overview.ok) return <ErrorPanel kind={overview.kind} t={t} />;
  return (
    <FinopsDashboard
      overview={overview.value}
      showback={showback.ok ? showback.value : null}
      t={t}
      locale={locale}
    />
  );
}

export default async function HomePage() {
  const { t, locale } = await getI18n();
  const result = await attempt(currentOperator());
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  const role = result.value.role;
  return (
    <>
      <PageBar crumbs={[{ label: t.nav.home }]} tour={{ role, screen: "home" }} t={t} />
      <RoleHome operator={result.value} t={t}>
        <Dashboard operator={result.value} t={t} locale={locale} />
      </RoleHome>
      <HelpPanel screen="home" t={t} />
    </>
  );
}
