# ERP public domains and origin routing

## Public hostname map

| Hostname | Origin listener | Service | Readiness |
|---|---:|---|---|
| erp.partstator.ir | Docker network `web-edge` → `erp-web:8080` | Static ERP web shell | Container definition and OIDC PKCE login shell implemented |
| identity.partstator.ir | Docker network `identity-edge` → `keycloak:8080` | Keycloak | Compose import of the Statour realm, public PKCE client and initial roles implemented |
| api.erp.partstator.ir | Docker network `gateway-edge` → `api-gateway:8000` | API Gateway | OIDC/JWKS validation and module proxy implemented |

The Core, Inventory, HR and Finance APIs remain private upstreams. The gateway is the only intended public API origin; Finance routes are tenant-scoped and require verified OIDC identity, active Core membership and finance write permissions.

## CDN and TLS

- Point the three exact host records to the existing origin IP. Preserve the Host header.
- Keep proxying enabled if that matches the existing site policy.
- Use Full (strict) CDN-to-origin TLS after valid origin certificates exist for all three names.
- Forward X-Forwarded-Proto, X-Forwarded-For and X-Real-IP.
- Do not use wildcard Nginx server names or catch-all routes for ERP.
- Never edit or replace existing Parts, Forsat or Finance virtual hosts as part of this deployment.

## Nginx origin contract

Append only three exact-host server blocks to the shared configuration. The edge Nginx container is attached only to three dedicated, internal Docker networks; it must not proxy to 127.0.0.1 (that address would refer to the Nginx container itself):

- erp.partstator.ir -> http://erp-web:8080 on the dedicated web-edge network
- identity.partstator.ir -> http://keycloak:8080 on the dedicated identity-edge network
- api.erp.partstator.ir -> http://api-gateway:8000 on the dedicated gateway-edge network

Use independent certificate paths, HTTP-to-HTTPS redirects and proxy headers. Back up the shared config, run nginx -t, and reload only after validation. The current repository work has not changed the production Nginx configuration.

## Identity and authorization gates

- Keycloak realm: statour.
- Public client: erp-web, Authorization Code + PKCE S256, no implicit or password grant.
- API audience: erp-api.
- Gateway validates issuer, signature/JWKS, expiry, audience, authorized party and ERP role. It checks the selected tenant against the Core registry for every module request.
- The gateway validates the selected X-Tenant-ID against the authoritative Core tenant-membership registry on each tenant-scoped request; the client-supplied tenant ID is never trusted by itself.
- Core owns the tenant and membership registry. Platform administrators create tenants and assign users by their immutable Keycloak subject (sub). The gateway verifies active membership against Core before forwarding any tenant-scoped module request.
- Users may belong to multiple tenants; the UI lets them select an active tenant, and the gateway verifies that selection server-side.
- Finance is routed through its isolated tenant-scoped service; the gateway verifies active tenant membership and the Finance role for writes.

## Deployment gate

Do not publish the DNS routes until all three origin listeners pass health checks and TLS is valid. The web shell, realm import, gateway and Compose wiring are committed to the ERP branch, but no production containers, CDN origin routes or Nginx server blocks have been deployed by this change.


## Deployment automation

A separate manual GitHub Actions workflow, `.github/workflows/erp-deploy.yml`, deploys the isolated checkout under `/srv/statour-erp`. It creates a private environment file only on first deployment, starts the dedicated Compose project, waits for local health checks, then adds only the three ERP vhosts inside a marker-delimited block. It backs up the shared Nginx config, validates with `nginx -t`, provisions individual certificates and runs HTTPS smoke tests. It does not replace the Parts/Forsat/Finance config blocks.

The workflow has not been run from this session. It requires the existing `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PORT` and `DEPLOY_FINGERPRINT` repository secrets plus approval of the GitHub `production` environment. Do not treat the domains as live until that workflow completes successfully.


## Current live-domain incident

The repository contains the intended hostname-to-listener mapping, but this branch has not been deployed and its manual deployment workflow has not completed. Therefore the repository alone cannot make these hostnames resolve to the ERP. If a browser currently displays the LMS or Mobina Fanavaran site on one of the ERP hostnames, the request is reaching an existing/default origin virtual host or a CDN/DNS origin mapping, not the ERP listener.

Before changing anything, inspect the authoritative DNS/CDN records for the exact three ERP hostnames and inspect the active origin Nginx server_name blocks. Only add the three exact ERP host blocks if absent; never replace the default config or edit existing LMS/Parts/Forsat/Finance vhosts. Validate with nginx -t, reload only after success, then verify each hostname independently. The deploy workflow remains gated on production secrets and environment approval.


### Reverse-proxy network safety correction

The shared edge Nginx is a container, so `127.0.0.1:181xx` inside its config would incorrectly target the Nginx container itself. The deployment now creates three dedicated internal Docker networks and attaches the existing edge container only to those networks. The Nginx upstreams use Compose service DNS names (`erp-web`, `keycloak`, `api-gateway`) and container ports. ERP database and internal service networks are not attached to the edge proxy. The host-loopback published ports remain only for origin-side readiness checks.


## Direct origin activation (without merging the Parts branch)

The deployment workflow is intentionally stored on the ERP feature branch. GitHub only accepts manual workflow-dispatch runs for workflow files present on the default branch; merging this PR would also trigger the repository's existing Parts CI/CD push workflow. To avoid an unintended Parts release, the ERP can be activated separately on the VPS by an authorized server operator:

1. Confirm the three DNS/CDN host records point to this VPS's public origin IP. Do not change any existing site records.
2. Confirm the CDN preserves the original Host header and supports HTTP-01 challenge traffic on port 80. Keep the current proxy policy; switch the CDN-to-origin TLS mode to Full (strict) only after the three origin certificates are issued.
3. On the VPS, run the standalone script from this branch as a user with Docker and Nginx-config permissions:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/mobinatec/parts/erp/modular-foundation/erp/deploy/deploy.sh -o /tmp/deploy-statour-erp.sh
   chmod 700 /tmp/deploy-statour-erp.sh
   sudo /tmp/deploy-statour-erp.sh
   ```

The script retrieves the branch into the isolated `/srv/statour-erp` folder, reuses the Parts integration secret from the existing Parts environment file without printing it (or prompts without echo if unavailable), preserves generated ERP database credentials, starts only the dedicated ERP Compose project, connects the edge proxy to the three ERP-only internal networks, backs up the shared Nginx file, adds only the three exact ERP host blocks, provisions certificates, validates Nginx and runs public HTTPS smoke tests. On failure it restores the prior Nginx file. It does not edit the existing Parts, LMS, Forsat or Finance virtual-host blocks and does not change DNS/CDN records.

Do not paste SSH private keys, production secrets or bootstrap passwords into chat. Do not consider the domains live until the script exits successfully and the three HTTPS checks pass. The server-side script has not been executed from this session.
