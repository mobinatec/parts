# ERP public domains and origin routing

This file is the deployment contract for the three public ERP hostnames. DNS/CDN records do not start services; the origin reverse proxy must route each hostname to its dedicated loopback listener.

## Hostname map

| Hostname | Origin listener | Intended service | Current state |
|---|---:|---|---|
| erp.partstator.ir | 127.0.0.1:18160 | ERP web shell / frontend | Not implemented yet |
| identity.partstator.ir | 127.0.0.1:18140 | Keycloak | Compose service defined; realm/client/bootstrap automation still pending |
| api.erp.partstator.ir | 127.0.0.1:18150 | ERP API gateway | Gateway service not implemented yet |

The existing Core, Finance, Inventory and HR APIs listen on loopback ports 18100, 18110, 18120 and 18130 respectively. They must not be exposed directly to the Internet. The API gateway on 18150 will be the only public API origin and will route internally to these services after authentication and tenant enforcement are implemented.

## CDN and TLS

- Point all three CDN records to the existing origin IP. Keep proxying enabled if that is the current site policy.
- Set CDN-to-origin TLS to Full (strict) once valid origin certificates exist for all three names.
- Preserve the original Host header and forward X-Forwarded-Proto, X-Forwarded-For and X-Real-IP.
- Do not use a wildcard route that could capture existing site hostnames.
- Do not change the existing Parts, Forsat, or Finance virtual hosts as part of ERP routing.

## Reverse-proxy contract

The eventual Nginx server blocks must be exact-host matches and must only be appended to the shared configuration:

- erp.partstator.ir -> http://127.0.0.1:18160
- identity.partstator.ir -> http://127.0.0.1:18140
- api.erp.partstator.ir -> http://127.0.0.1:18150

Each block must have its own certificate paths, HTTP-to-HTTPS redirect and proxy headers. Validate with nginx -t before reload. Back up the shared file before edits. Never replace the shared Nginx file or edit unrelated server blocks.

## Deployment gate

Do not publish the hostnames until their upstreams exist and pass health checks. In particular, a DNS/CDN success page is not proof that Keycloak is configured or that the ERP API/UI is ready. The current Compose foundation exposes Core/Finance/Inventory/HR and Keycloak on loopback only; the web shell and API gateway are follow-up implementation work.
