import { ErrorPanel } from "@/components/ErrorPanel";
import { HelpPanel } from "@/components/HelpPanel";
import { RoleHome } from "@/components/RoleHome";
import { RoleNav } from "@/components/RoleNav";
import { getI18n } from "@/i18n/server";
import { attempt, getOperator } from "@/lib/ops";

// Every request asks the API who the key belongs to: no caching of operator data.
export const dynamic = "force-dynamic";

export default async function HomePage() {
  const { t } = await getI18n();
  const result = await attempt(getOperator());
  if (!result.ok) return <ErrorPanel kind={result.kind} t={t} />;
  return (
    <>
      <RoleNav role={result.value.role} current="home" tour="home" t={t} />
      <RoleHome operator={result.value} t={t} />
      <HelpPanel screen="home" t={t} />
    </>
  );
}
