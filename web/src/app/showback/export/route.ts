import { opsClient } from "@/lib/ops";
import { exportShowback } from "@/lib/showback-export";

export const dynamic = "force-dynamic";

export function GET(request: Request): Promise<Response> {
  return exportShowback(request, opsClient());
}
