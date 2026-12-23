/**
 * A fake bank for navigation tests: a fetch that answers by method and path, from handlers a
 * test can change between steps. No network.
 */
import type { Recorded } from './fakes';

export type Handler = (req: Recorded) => { status: number; body?: unknown };

export function fakeBank(initial: Record<string, Handler | { status: number; body?: unknown }>) {
  const routes = new Map(Object.entries(initial));
  const calls: Recorded[] = [];
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    const req: Recorded = {
      url: String(input),
      method: init?.method ?? 'GET',
      headers: { ...(init?.headers as Record<string, string>) },
      body: init?.body as string | undefined,
    };
    calls.push(req);
    const route = routes.get(`${req.method} ${url.pathname}`);
    if (!route)
      return new Response(JSON.stringify({ error: 'NOT_FOUND', message: 'x' }), { status: 404 });
    const reply = typeof route === 'function' ? route(req) : route;
    return new Response(reply.status === 204 ? null : JSON.stringify(reply.body ?? {}), {
      status: reply.status,
    });
  }) as typeof fetch;
  return {
    impl,
    calls,
    on(key: string, handler: Handler | { status: number; body?: unknown }) {
      routes.set(key, handler);
    },
    bodies(key: string) {
      const [method, path] = key.split(' ');
      return calls
        .filter((c) => c.method === method && new URL(c.url).pathname === path)
        .map((c) => (c.body ? JSON.parse(c.body) : null));
    },
    keys(key: string) {
      const [method, path] = key.split(' ');
      return calls
        .filter((c) => c.method === method && new URL(c.url).pathname === path)
        .map((c) => c.headers['Idempotency-Key']);
    },
  };
}
