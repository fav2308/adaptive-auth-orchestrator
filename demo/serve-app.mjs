// The Orla app's web export (a recording target, not a product), served on one origin with
// the bank behind it: GET /<file> from the export, /v1/* proxied to the bank unchanged. The
// bank has no CORS on purpose, so the browser sees one origin, like a phone sees one base URL.
// Usage: node demo/serve-app.mjs <export dir> <port> <bank url>
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer, request } from "node:http";
import { extname, join, normalize } from "node:path";

const [root, port, bank] = process.argv.slice(2);
if (!root || !port || !bank)
  throw new Error("usage: serve-app.mjs <dir> <port> <bank url>");
const upstream = new URL(bank);

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json",
  ".png": "image/png",
  ".ico": "image/x-icon",
  ".ttf": "font/ttf",
  ".svg": "image/svg+xml",
};

function proxy(req, res) {
  const out = request(
    {
      host: upstream.hostname,
      port: upstream.port,
      method: req.method,
      path: req.url,
      headers: { ...req.headers, host: upstream.host },
    },
    (answer) => {
      res.writeHead(answer.statusCode ?? 502, answer.headers);
      answer.pipe(res);
    },
  );
  out.on("error", () => {
    res.writeHead(502);
    res.end();
  });
  req.pipe(out);
}

createServer((req, res) => {
  const path = decodeURIComponent(new URL(req.url ?? "/", "http://x").pathname);
  if (path.startsWith("/v1/")) return proxy(req, res);
  let file = normalize(join(root, path));
  if (
    !file.startsWith(normalize(root)) ||
    !existsSync(file) ||
    statSync(file).isDirectory()
  ) {
    file = join(root, "index.html");
  }
  res.writeHead(200, {
    "content-type": TYPES[extname(file)] ?? "application/octet-stream",
  });
  createReadStream(file).pipe(res);
}).listen(Number(port), "127.0.0.1", () =>
  console.log(`app on http://127.0.0.1:${port}`),
);
