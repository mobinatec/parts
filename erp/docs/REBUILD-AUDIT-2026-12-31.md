# ERP Rebuild Audit — 2026-12-31

## Scope and safety

This is a read-only source audit recorded on the isolated branch `erp/rebuild-foundation-2026-12-31`.
No production host, running container, database, volume, DNS record, or shared Nginx configuration was changed.
The Parts production workflow remains separate. Do not run a production deployment from this branch.

## Repository facts verified

- Repository: `mobinatec/parts`; default branch: `main`.
- Existing ERP source is under `erp/`.
- Existing automation already includes:
  - `.github/workflows/erp-ci.yml`
  - `.github/workflows/erp-deploy.yml`
  - `.github/workflows/erp-web-deploy.yml`
- The existing ERP CI runs on ERP path changes for branches matching `erp/**` and on `main`; it includes Python compilation, selected tests, migration checks, JavaScript syntax checks, and deployment-script validation.
- The existing full ERP deploy workflow is triggered by successful CI on `main` (or manual dispatch / a dated schedule), checks out `main`, and deploys to `/srv/statour-erp`.
- The existing web-only deploy workflow listens to pushes on the legacy branch `erp/modular-foundation` and rebuilds the production `erp-web` container.
- Existing Compose project name is `statour-erp`; service databases and volumes are separated, and public host ports are loopback-bound.
- Existing architecture documentation describes isolated bounded contexts for Core, Finance, Inventory, HR, Identity and Authorization.
- Existing README explicitly says this is a foundation, not a finished ERP; finance gateway exposure, complete workflows, audit coverage, event delivery and production readiness remain incomplete.

## Immediate risks / inconsistencies requiring correction before any production deploy

1. Deployment automation is not aligned to the rebuild branch: the full deploy checks out `main`; the web-only deploy targets the old `erp/modular-foundation` branch.
2. The full deploy workflow contains a historical scheduled certificate retry and date-specific guard. This is not a suitable permanent deployment mechanism and must be removed/replaced after checking current production certificate state.
3. ERP deployment modifies the shared edge Nginx configuration and connects the shared proxy to ERP networks. This needs strict block-scoped edits, backup, validation, reload, and a tested rollback; no unrelated vhost may change.
4. The deploy script can create persistent production credentials and databases. It must not be run until the current host state, existing data, secret alignment, and backup/restore path are verified.
5. The Parts CI/CD workflow deploys the Parts application from `main`. ERP changes must not broaden or alter that deployment behavior.
6. Current ERP documentation and code show partial foundation capabilities; passing the current CI is not proof of business completeness or production readiness.

## Rebuild execution policy

- Work on this isolated branch; do not push ERP changes directly to `main`.
- Keep the existing Parts application and its production deployment untouched.
- Do not run `docker system prune`, volume deletion, or broad cleanup.
- Do not deploy to production until source audit, CI, data ownership, security, backup/restore, integration contract tests, and isolated deployment checks pass.
- Production deploy must be explicitly scoped to ERP-only services and must verify the existing Parts/Codesazan/Forsat services remain healthy.
- No production seed/demo data. QA fixtures must be isolated from production.

## Next audit tasks

1. Audit every ERP frontend page, API route, model, migration, authorization dependency, and integration adapter.
2. Build a module-by-module capability matrix separating implemented, partially implemented, missing, and unsafe behavior.
3. Verify the Parts snapshot and signed event contracts against the current Parts backend implementation.
4. Review tenant isolation and Finance API exposure before enabling financial workflows.
5. Replace legacy branch/deploy triggers with a deliberate release strategy only after the full workflow and current host state are understood.
6. Define acceptance tests for one real end-to-end order → payment → finance document → settlement workflow, initially with inventory synchronization read-only.

## Current status

Audit branch created. This document records repository-level findings only. No deployment has been attempted and no claim of production readiness is made.
