import Link from "next/link";

import type { Messages } from "@/i18n/messages";
import type { OpsErrorKind } from "@/lib/ops";

const MESSAGE: Record<OpsErrorKind, keyof Messages["errors"]> = {
  not_configured: "notConfigured",
  unauthorized: "unauthorized",
  forbidden: "unauthorized",
  unavailable: "unavailable",
  http: "unavailable",
};

export function ErrorPanel({ kind, t }: { kind: OpsErrorKind; t: Messages }) {
  return (
    <section className="panel panel--error" role="alert">
      <h1>{t.errors.title}</h1>
      <p>{t.errors[MESSAGE[kind]]}</p>
      <Link className="button" href="/" prefetch={false}>
        {t.errors.retry}
      </Link>
    </section>
  );
}
