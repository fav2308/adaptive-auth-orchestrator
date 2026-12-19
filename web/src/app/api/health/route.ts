/** Liveness of the dashboard itself (not of the API): used by the container healthcheck. */
export function GET(): Response {
  return Response.json({ status: "ok" });
}
