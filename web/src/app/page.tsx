import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { RoleHome } from "@/components/RoleHome";
import { PageBar } from "@/components/shell/PageBar";
import { getI18n } from "@/i18n/server";
import { attempt } from "@/lib/ops";
import { currentOperator } from "@/lib/session";

// Every request asks the API who the key belongs to: no caching of operator data.
export const dynamic = "force-dynamic";

export default async function HomePage() {
  const { t } = await getI18n();
  const result = await attempt(currentOperator());
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  const role = result.value.role;
  return (
    <>
      <PageBar crumbs={[{ label: t.nav.home }]} tour={{ role, screen: "home" }} t={t} />
      <RoleHome operator={result.value} t={t} />
      <HelpPanel screen="home" t={t} />
    </>
  );
}
