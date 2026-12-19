# ADR-0050: Publish images to GHCR on a tag, and a self-hosted compose
**Status:** Accepted · **Date:** 2026-12-18

## Context
Phase 4, step 7. Product decision C(i): no paid hosting. Someone who wants to run the
orchestrator today has to clone the repository and build it, and the only compose file is
the development one: it loads public demo keys, publishes the Postgres and Redis ports and
uses public default secrets.

## Decision
1. **Images on GitHub Container Registry, on a version tag.**
   - **Trigger:** `.github/workflows/release.yml` runs on a `vX.Y.Z` tag.
   - **What it publishes:** the API image and the dashboard image, for `linux/amd64` and
     `linux/arm64`.
   - **Tags:** `X.Y.Z`, `X.Y` and `latest`.
   - **Supply chain:** each image carries an SBOM and build provenance (`mode=max`), plus a
     signed GitHub attestation.
   - **Version check:** the tag must match the version in `pyproject.toml` and
     `web/package.json`, or nothing is published.
   - **Cost:** GHCR is free for public packages. The packages must be made public once, by
     hand, in their settings.
   - **Token:** the workflow uses the `GITHUB_TOKEN` of the run, with `packages: write` only in
     that job. No long-lived secret.
2. **`deploy/compose.yml` runs a published release**, chosen by `AAO_VERSION`. Compared with
   the development compose:
   - It uses `AAO_ENVIRONMENT=production`, so demo keys are refused.
   - The Postgres password must come from `deploy/.env`, or Compose refuses to start.
   - Postgres and Redis have no published ports.
   - The API and the dashboards listen on `127.0.0.1`.
   - The API and dashboard containers are read-only.
   - `/inspect` is off, and the LLM agents are off by default.
   - Migrations and the catalog seeds run in a one-shot `migrate` service that the API waits
     for.
3. **Operator keys are created after the first start.** A dashboard without its key says so,
   so the first `up` works. Keys are then created with the CLI inside the API container, and
   a second `up` restarts the dashboards.
4. **The release path is tested on every pull request.** The `docker` CI job builds both
   images and runs `deploy/smoke.sh` on them, which:
   - starts the self-hosted stack and checks the health endpoint;
   - creates one operator key per role and opens each dashboard;
   - checks that no demo key was loaded;
   - removes everything it created.
5. **TLS, login and backups are the operator's.** The runbook
   (`docs/runbooks/self-hosting.md`) covers a reverse proxy, a private network for the
   dashboards, `pg_dump`, and upgrades.

## Consequences
- A release is a tag.
  - The notes live in `docs/releases/vX.Y.Z.md`.
  - The workflow refuses a tag without the notes or without its CHANGELOG section.
  - After both images are out, the workflow creates the GitHub Release from the notes.
- The actions are pinned by major version, as in the rest of CI. Pinning them by commit is
  safer for a job that can push packages; that is left as a follow-up.
- The catalogs in the image are SYNTHETIC. A real deployment would load its own with the
  CLI, and is out of scope for the prototype.
