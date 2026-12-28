# ERP public domains and origin routing

## Public hostname map

| Hostname | Origin listener | Service | Readiness |
|---|---:|---|---|
| erp.partstator.ir | Docker network `web-edge` → `erp-web:8080` | Static ERP web shell | Container definition and OIDC PKCE login shell implemented |
| identity.partstator.ir | Docker network `identity-edge` → `keycloak:8080` | Keycloak | Compose import of the Statour realm, public PKCE client and initial roles implemented |
| api.erp.partstator.ir | Docker network `gateway-edge` → `api-gateway:8000` | API Gateway | OIDC/JWKS validation and module proxy implemented |

The Core, Inventory and HR APIs remain private upstreams. The gateway is the only intended public API origin. The Finance API is deliberately withheld at the gateway until tenant-aware data isolation and OIDC authorization are completed; its current data model is not yet safe for multiple independent tenants.

## CDN and TLS

- Point the three exact host records to the existing origin IP. Preserve the Host header.
- Keep proxying enabled if that matches the existing site policy.
- Use Full (strict) CDN-to-origin TLS after valid origin certificates exist for all three names.
- Forward X-Forwarded-Proto, X-Forwarded-For and X-Real-IP.
- Do not use wildcard Nginx server names or catch-all routes for ERP.
- Never edit or replace existing Parts, Forsat or Finance virtual hosts as part of this deployment.

## Nginx origin contract

Append only three exact-host server blocks to the shared configuration. The edge Nginx container is attached only to three dedicated, internal Docker networks; it must not proxy to 127.0.0.1 (that address would refer to the Nginx container itself):

- erp.partstator.ir -> http://127.0.0.1:18160
- identity.partstator.ir -> http://127.0.0.1:18140
- api.erp.partstator.ir -> http://127.0.0.1:18150

Use independent certificate paths, HTTP-to-HTTPS redirects and proxy headers. Back up the shared config, run nginx -t, and reload only after validation. The current repository work has not changed the production Nginx configuration.

## Identity and authorization gates

- Keycloak realm: statour.
- Public client: erp-web, Authorization Code + PKCE S256, no implicit or password grant.
- API audience: erp-api.
- Gateway validates issuer, signature/JWKS, expiry, audience, authorized party and ERP role. It checks the selected tenant against the Core registry for every module request.
- The gateway checks the selected X-Tenant-ID against the signed tenant_ids membership list in the verified token before forwarding it.
- Core owns the tenant and membership registry. Platform administrators create tenants and assign users by their immutable Keycloak subject (sub). The gateway verifies active membership against Core before forwarding any tenant-scoped module request.
- Users may belong to multiple tenants; the UI lets them select an active tenant, and the gateway verifies that selection server-side.
- Finance routes return 503 until tenant scoping is implemented in the Finance data model and its authorization adapter.

## Deployment gate

Do not publish the DNS routes until all three origin listeners pass health checks and TLS is valid. The web shell, realm import, gateway and Compose wiring are committed to the ERP branch, but no production containers, CDN origin routes or Nginx server blocks have been deployed by this change.


## Deployment automation

A separate manual GitHub Actions workflow, `.github/workflows/erp-deploy.yml`, deploys the isolated checkout under `/srv/statour-erp`. It creates a private environment file only on first deployment, starts the dedicated Compose project, waits for local health checks, then adds only the three ERP vhosts inside a marker-delimited block. It backs up the shared Nginx config, validates with `nginx -t`, provisions individual certificates and runs HTTPS smoke tests. It does not replace the Parts/Forsat/Finance config blocks.

The workflow has not been run from this session. It requires the existing `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PORT` and `DEPLOY_FINGERPRINT` repository secrets plus approval of the GitHub `production` environment. Do not treat the domains as live until that workflow completes successfully.


## Finance gateway status clarification

The current gateway routes the Finance module through the tenant-aware ERP finance service, in addition to Inventory and HR. Finance routes require OIDC validation and Core tenant-membership authorization. The earlier note that Finance was withheld is obsolete.

## Current live-domain incident

The repository contains the intended hostname-to-listener mapping, but this branch has not been deployed and its manual deployment workflow has not completed. Therefore the repository alone cannot make these hostnames resolve to the ERP. If a browser currently displays the LMS or Mobina Fanavaran site on one of the ERP hostnames, the request is reaching an existing/default origin virtual host or a CDN/DNS origin mapping, not the ERP listener.

Before changing anything, inspect the authoritative DNS/CDN records for the exact three ERP hostnames and inspect the active origin Nginx server_name blocks. Only add the three exact ERP host blocks if absent; never replace the default config or edit existing LMS/Parts/Forsat/Finance vhosts. Validate with nginx -t, reload only after success, then verify each hostname independently. The deploy workflow remains gated on production secrets and environment approval.


### Reverse-proxy network safety correction

The shared edge Nginx is a container, so `127.0.0.1:181xx` inside its config would incorrectly target the Nginx container itself. The deployment now creates three dedicated internal Docker networks and attaches the existing edge container only to those networks. The Nginx upstreams use Compose service DNS names (`erp-web`, `keycloak`, `api-gateway`) and container ports. ERP database and internal service networks are not attached to the edge proxy. The host-loopback published ports remain only for origin-side readiness checks.
