import "server-only";

import { OpsError, type OpsClient } from "./ops";
import { isPeriod } from "./period";

const STATUS: Record<OpsError["kind"], number> = {
  not_configured: 500,
  unauthorized: 403,
  forbidden: 403,
  unavailable: 503,
  http: 502,
};

/**
 * CSV of every cost center in a month, fetched server side: the browser downloads the file
 * without ever holding the operator key.
 */
export async function exportShowback(request: Request, client: OpsClient): Promise<Response> {
  const period = new URL(request.url).searchParams.get("period");
  if (!isPeriod(period)) return new Response("period must be YYYY-MM\n", { status: 400 });
  try {
    const csv = await client.getText(`/ops/showback?period=${period}&format=csv`);
    return new Response(csv.body, {
      headers: {
        "Content-Type": csv.contentType,
        "Content-Disposition": `attachment; filename="showback-${period}.csv"`,
        "Cache-Control": "no-store",
      },
    });
  } catch (error) {
    if (!(error instanceof OpsError)) throw error;
    return new Response(`showback export failed: ${error.kind}\n`, {
      status: STATUS[error.kind],
    });
  }
}
