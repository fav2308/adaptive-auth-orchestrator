import { Glossary } from "@/components/Glossary";
import { RoleNav } from "@/components/RoleNav";
import { getI18n } from "@/i18n/server";
import { attempt, getOperator } from "@/lib/ops";

export const dynamic = "force-dynamic";

/** The terms of the dashboard. Readable even when the API is down: the nav needs the role. */
export default async function GlossaryPage() {
  const { t } = await getI18n();
  const operator = await attempt(getOperator());
  return (
    <>
      {operator.ok && <RoleNav role={operator.value.role} current="glossary" t={t} />}
      <Glossary t={t} />
    </>
  );
}
