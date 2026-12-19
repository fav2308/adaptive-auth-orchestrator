import Link from "next/link";

import { getI18n } from "@/i18n/server";

/** A case that is not pending: unknown, or a verdict was already recorded. */
export default async function CaseNotFound() {
  const { t } = await getI18n();
  return (
    <section className="panel">
      <p>{t.verdict.errors.gone}</p>
      <Link href="/reviews">← {t.reviews.back}</Link>
    </section>
  );
}
