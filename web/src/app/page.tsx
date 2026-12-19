import { ErrorPanel } from "@/components/ErrorPanel";
import { RoleHome } from "@/components/RoleHome";
import { getI18n } from "@/i18n/server";
import { getOperator, OpsError, type OperatorView } from "@/lib/ops";

// Every request asks the API who the key belongs to: no caching of operator data.
export const dynamic = "force-dynamic";

export default async function HomePage() {
  const { t } = await getI18n();
  let operator: OperatorView;
  try {
    operator = await getOperator();
  } catch (error) {
    if (error instanceof OpsError) return <ErrorPanel kind={error.kind} t={t} />;
    throw error;
  }
  return <RoleHome operator={operator} t={t} />;
}
