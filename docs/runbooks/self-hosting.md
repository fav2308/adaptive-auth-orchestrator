# Runbook: run the published images (self-hosted)

The release workflow publishes two images to GitHub Container Registry (GHCR) for each version
tag (ADR-0050):

| Image | Runs |
|---|---|
| `ghcr.io/fav2308/adaptive-auth-orchestrator:<version>` | API, CLI, migrations |
| `ghcr.io/fav2308/adaptive-auth-orchestrator-web:<version>` | operator dashboard |

Each is built for `linux/amd64` and `linux/arm64`, with an SBOM and a signed build provenance.
There is no hosted instance: you run it on a machine of yours, with Docker Compose.

> Every catalog shipped with the image is SYNTHETIC (prices, consumers, policies). This is a
> prototype: do not send real personal data to it.

## What you need
- Docker with Compose v2, and about 2 GB of RAM.
- A private network for the dashboards: they have no login in v0.1. Whoever reaches one acts
  with its operator key (ADR-0040).

## First start
1. Write the settings:
   ```bash
   cp deploy/.env.example deploy/.env
   openssl rand -hex 24              # paste it as POSTGRES_PASSWORD in deploy/.env
   echo "k1:$(openssl rand -base64 32)"  # paste it as AAO_PII_ENCRYPTION_KEYS
   openssl rand -base64 32           # paste it as AAO_PII_INDEX_KEY
   ```
   Set `AAO_VERSION` to the release you want, without the `v` (for example `0.1.0`).
   The two CPF keys (ADR-0051) seal the CPFs that consumers send and index them for search.
   The API does not start without them. Keep a copy apart from the database backups: a
   backup without its keys holds CPFs nobody can read or find.
2. Start the stack:
   ```bash
   docker compose -f deploy/compose.yml --env-file deploy/.env up -d --wait
   curl localhost:8000/health
   ```
   - A one-shot `migrate` service applies the migrations and loads the catalogs.
   - Then the API starts, with Postgres and Redis on the Compose network only.
   - The dashboards start too. Until they have a key, each one only says that it has none.
3. Create one operator key per dashboard, and a consumer key for each system that calls the
   decision API. Each key is printed once; only its hash is kept.
   ```bash
   cli="docker compose -f deploy/compose.yml --env-file deploy/.env exec api python -m orchestrator.cli"
   $cli operators create --operator ana --role analyst --approved-by <you>
   $cli operators create --operator fabio --role finops --approved-by <you>
   $cli apikeys create --consumer <consumer_id> --approved-by <you>
   ```
   The API reloads keys from Postgres every `AAO_CATALOG_REFRESH_SECONDS` (30 s by default),
   so a new key works within that time, and so does a revocation.
4. Put the two operator keys in `deploy/.env` (`AAO_ANALYST_OPERATOR_KEY`,
   `AAO_FINOPS_OPERATOR_KEY`), then run the same `up -d --wait` again. Only the dashboards
   restart.

## Addresses
Everything listens on `127.0.0.1`. Change a port in `deploy/.env` if it is taken.

| Service | Address |
|---|---|
| API | <http://localhost:8000> |
| FinOps dashboard | <http://localhost:3100> |
| Analyst dashboard | <http://localhost:3101> |

To expose the API beyond the machine, put a reverse proxy with TLS in front of it, for example
Caddy or nginx. Keep the dashboards private, for example behind a VPN or an SSH tunnel.

## Check that it works
`deploy/smoke.sh` runs in CI on every pull request, against the images that the CI just built.
It needs `curl` and `openssl`, and it removes everything it created, volumes included. Run it
on your machine before an upgrade:
```bash
AAO_VERSION=0.1.0 deploy/smoke.sh
```

## Upgrade
1. Read the release notes and the CHANGELOG.
2. Back up the database (below).
3. Change `AAO_VERSION` in `deploy/.env`.
4. Run `up -d --wait` again. The `migrate` service applies the new migrations before the new
   API starts. If they fail, `up` stops before the API is replaced.

Rollback means restoring the backup and the previous version. Migrations are not reversed
automatically.

## Back up and restore
The audit trail and the cost events are append-only and live in Postgres (the `pgdata`
volume). Redis holds idempotency keys and features, which can be rebuilt; it is kept with
`appendonly` anyway.

Back up:
```bash
docker compose -f deploy/compose.yml --env-file deploy/.env exec -T postgres \
  pg_dump -U orchestrator -Fc orchestrator > aao-$(date +%F).dump
```

Restore, on a stopped API:
```bash
docker compose -f deploy/compose.yml --env-file deploy/.env stop api web-finops web-analyst
docker compose -f deploy/compose.yml --env-file deploy/.env exec -T postgres \
  pg_restore -U orchestrator -d orchestrator --clean --if-exists < aao-<date>.dump
```

## CPF keys
- **Back up** `AAO_PII_ENCRYPTION_KEYS` and `AAO_PII_INDEX_KEY` with the other secrets, never
  in the same place as the database dump.
- **Rotate the encryption key**: put a new key first and keep the old one after it, e.g.
  `AAO_PII_ENCRYPTION_KEYS=k2:<new>,k1:<old>`, then `up -d --wait`. New CPFs are sealed with
  `k2`; old ones still open with `k1`. Never remove a key while rows sealed with it exist.
- **The index key cannot be rotated in place**: every stored index would stop matching. Leave
  it as it is; changing it needs a re-index, not available yet (ADR-0051).

## What is different from `make up`
| | `make up` (development) | `deploy/compose.yml` |
|---|---|---|
| Images | built from the source | the published, tagged release |
| Demo keys | loaded (public, SYNTHETIC) | never (`AAO_ENVIRONMENT=production`) |
| Postgres and Redis ports | published | Compose network only |
| Secrets | public local defaults | required in `deploy/.env` |
| CPF keys | fixed SYNTHETIC local keys | required, yours (ADR-0051) |
| `/inspect` page | on | off |
| LLM agents | `fake` | `off` by default |
| Containers | read-write | API and dashboards read-only, `/tmp` in memory |

## Cut a release (maintainers)
1. Merge everything the release contains into `main`, with CI green.
2. In one pull request:
   - set the version in `pyproject.toml` and in `web/package.json` (with its lockfile);
   - move `## [Unreleased]` in `CHANGELOG.md` to `## [X.Y.Z] - date`;
   - write `docs/releases/vX.Y.Z.md`, which becomes the GitHub Release text.
3. After it merges, tag `main`. On github.com, Releases, "Draft a new release": a new tag
   is created only when the release is published, so publish it; the workflow then fills in
   the notes. From a terminal:
   ```bash
   git tag -a vX.Y.Z -m "vX.Y.Z"
   ```
   ```bash
   git push origin vX.Y.Z
   ```
4. The release workflow:
   - checks that the tag matches both versions, and that the notes and the CHANGELOG
     section exist;
   - publishes both images;
   - creates the GitHub Release.

   If a check fails, nothing is published.
5. The first time only: in GitHub, under Packages, make both packages public. GHCR packages
   start private, even for a public repository.

