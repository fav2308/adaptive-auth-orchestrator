import { Glossary } from "@/components/Glossary";
import { PageBar } from "@/components/shell/PageBar";
import { getI18n } from "@/i18n/server";

export const dynamic = "force-dynamic";

/** The terms of the dashboard. Readable even when the API is down (the sidebar copes). */
export default async function GlossaryPage() {
  const { t } = await getI18n();
  return (
    <>
      <PageBar crumbs={[{ label: t.shell.groups.help }, { label: t.nav.glossary }]} t={t} />
      <Glossary t={t} />
    </>
  );
}
