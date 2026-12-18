const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface Recorded {
  eventId: string;
  late: boolean;
}

/** The verdict a redirect says was just recorded (`?recorded=<id>&late=1`), if well formed. */
export function recordedFrom(params: Record<string, string | string[] | undefined>): Recorded | null {
  const { recorded, late } = params;
  if (typeof recorded !== "string" || !UUID.test(recorded)) return null;
  return { eventId: recorded, late: late === "1" };
}
