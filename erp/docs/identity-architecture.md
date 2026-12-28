# Central Identity and Access Management (IAM)

## Architecture decision

Status: selected for the ERP foundation; production rollout remains gated by the security checklist.

Selected components:
- Keycloak 26.8.x: authentication, SSO, MFA, OIDC/OAuth 2.0, identity brokering and sessions.
- OpenFGA: relationship-based fine-grained authorization (ReBAC), with role and contextual checks modeled in the authorization graph.
- ERP Core: authoritative tenant, legal-entity, branch, membership, business-role, module and lifecycle registry.
- OIDC Authorization Code + PKCE: browser/mobile sign-in contract. Service-to-service uses OAuth client credentials or workload identity, never human passwords.
- SCIM: provisioning integration boundary. Keycloak documents its SCIM API as Preview, so ERP provisioning must not depend on it as the only path. Initially use a provider adapter over Keycloak Admin REST; expose a standards-oriented SCIM 2.0 facade for external HR/IdP integrations.

## Tenancy model

The ERP is a product installable by multiple independent companies. Tenant, legal entity, branch and Keycloak organization are different concepts.

1. ERP Core owns tenant, legal entity, branch, tenant membership, identity link and business-role assignments.
2. Keycloak Organizations supports B2B onboarding/federation, but is not the authoritative ERP tenant database.
3. Default mode: shared Keycloak realm per environment. A person may belong to multiple ERP tenants. Tenant selection occurs after login and is verified by Core.
4. High-isolation mode: dedicated realm or dedicated Keycloak deployment per customer. Do not create a realm per branch.
5. Every business query and mutation is tenant-scoped server-side. Never trust a client-supplied tenant ID, URL, header or custom claim without checking active membership and permissions.
6. Tenant IDs are opaque UUIDs and appear in unique constraints, audit records, outbox events, cache keys and authorization tuples.

## Trust boundaries and request flow

1. Browser/mobile redirects to Keycloak using Authorization Code + PKCE S256.
2. Keycloak authenticates the user and returns OIDC tokens.
3. APIs validate signature through issuer JWKS, exact issuer and audience, expiry, not-before, allowed algorithms and token type.
4. API resolves issuer plus subject to an ERP identity link. Email is not a stable account key.
5. Client selects a tenant. Core verifies active membership and status; a tenant ID in a request header is never sufficient proof.
6. Core authorization adapter checks the action against OpenFGA with tenant and branch context. Domain services still enforce business invariants.
7. Privileged actions create audit records with actor, tenant, action, resource, decision, correlation ID and timestamp.

## Authorization model

Use a hybrid model:
- RBAC: tenant owner/admin, finance manager, accountant, warehouse manager, HR manager, sales manager and auditor.
- ReBAC: membership in tenant, branch assignment, employee-manager relationship, record ownership and partner access to shared contracts.
- ABAC/contextual conditions: sensitivity, amount thresholds, approval state, device/session assurance and segregation of duties.

OpenFGA is the centralized relationship decision service. Core owns role catalog and assignment lifecycle. Avoid adding a second general-purpose policy engine until a real use case requires OPA or Cedar. Maker-checker rules must also be enforced in domain workflows: a user cannot approve their own sensitive transaction.

Initial resource types: user, tenant, legal_entity, branch, module, role, employee, warehouse, financial_account, document and approval.

## Identity lifecycle

- Invite, accept, activate, suspend, terminate, recover and delete are distinct audited transitions.
- HR is the source of employment status; Core consumes HR events and controls ERP membership status.
- External customer/partner identities can be invited by tenant administrators and federated from their corporate IdP.
- Provisioning adapters support Keycloak Admin REST initially; SCIM 2.0 facade/connectors follow for enterprise HR/IdP integration.
- Keep identity profile data minimal. Business profile and employment data remain in their owning ERP modules.

## Clients and protocols

- Web: OIDC public client, Authorization Code + PKCE, no browser client secret.
- Native mobile: Authorization Code + PKCE through system browser and OS secure storage; no embedded webview login.
- APIs: validate access tokens; use explicit audience distinct from ID token.
- Core/Finance/Inventory/HR workers: confidential service identities with narrowly scoped client credentials or workload identity.
- Enterprise federation: OIDC or SAML; LDAP/AD only where required by the customer.
- Prohibit password grant, implicit flow, wildcard redirect URIs, shared service accounts and long-lived browser tokens.

## Security baseline

- MFA for privileged users; phishing-resistant WebAuthn/passkeys preferred for administrators and finance approvers.
- Initial access-token lifetime 5-10 minutes; refresh-token rotation/reuse detection where supported.
- PKCE S256, exact redirect URI matching, TLS externally and trusted proxy headers.
- Never log tokens/secrets. Rate-limit login, registration, recovery and invitations.
- Separate break-glass accounts, offline recovery and alerting.
- Rotate keys and credentials; rehearse backup/restore and session revocation.
- Never expose Keycloak Admin Console, OpenFGA API, database ports or service admin endpoints publicly.
- Pin production images to reviewed immutable versions/digests.
- Validate cross-tenant access for every module; fail closed if identity or authorization services are unavailable.

## Hybrid deployment

Self-host Keycloak with its own PostgreSQL database and OpenFGA with a separate PostgreSQL database. Tenants may federate to Entra ID, another OIDC/SAML IdP or LDAP/AD while ERP retains its tenant registry and authorization policy. A managed IdP may be added behind the same provider interface.

Public ingress and TLS are separate deployment concerns. Compose binds Keycloak to loopback and does not change shared Nginx or other sites. Production must configure IAM_PUBLIC_URL, TLS termination, trusted proxy headers, health/readiness and verify issuer discovery from browser and service networks.

## Implementation phases

1. Infrastructure: isolated Keycloak/OpenFGA services, separate databases and private networks.
2. Core registry: migrations for tenants, memberships, identity links, invitations, service clients, role catalog and audit.
3. Provider adapter: provider-neutral interface and Keycloak adapter; tenant selection and membership validation.
4. Authorization: versioned OpenFGA model, model tests, Core-managed tuple writer and check API.
5. App integration: web BFF, native PKCE, API audiences, module permissions, maker-checker and audit.
6. Lifecycle: SCIM 2.0 facade/connectors, HR-driven provisioning, deprovisioning, access reviews and security monitoring.

## Acceptance criteria

- Cross-tenant read/write tests fail closed in every module.
- A user belonging to two tenants cannot switch context without a fresh Core membership check.
- Suspended memberships cannot access APIs.
- ID tokens are never accepted as API access tokens.
- Invalid issuer, audience, signature, expiry, nonce or redirect URI is rejected.
- Finance approvers cannot approve their own sensitive transactions.
- Service credentials are isolated and least-privileged.
- Keycloak/OpenFGA are not publicly reachable except user-facing Keycloak HTTPS endpoints.
- Backup restore and key rotation are rehearsed.
- Provider replacement does not require changing domain modules.

## References

- Keycloak 26.8 server administration: https://www.keycloak.org/docs/26.8.0/server_admin/
- OpenFGA: https://openfga.dev/docs/fga
- OpenFGA configuration: https://openfga.dev/docs/getting-started/setup-openfga/configuration
- OAuth 2.0 Security BCP (RFC 9700): https://www.rfc-editor.org/rfc/rfc9700.html


## ERP web and API gateway bootstrap

The ERP web shell uses the public Keycloak realm `statour` and client `erp-web` with Authorization Code + PKCE (S256). The realm export is mounted read-only and imported at Keycloak startup. The gateway validates RS256 access tokens against the realm JWKS and requires the `erp-api` audience and a UUID `tenant_id` claim. Never add a user-controlled tenant header as an authorization fallback.

The realm export defines `erp-user` and `finance-admin` roles and an `ERP Administrators` group. After the first deployment, an operator must sign in to the Keycloak administration console, create named user accounts, require MFA for privileged users, assign each user to the correct group/roles, and establish tenant membership through the Core registry. No default business user or password is included in source control.

Finance is intentionally not exposed through the gateway until Finance records and authorization become tenant-scoped. The separate Finance portal remains a distinct application during this stage.


## Tenant registry lifecycle

Core is the authoritative owner of tenant records and user memberships. Platform administrators receive the `platform-admin` realm role (through the `ERP Platform Administrators` group). They create a tenant through `POST /api/v1/platform/tenants`, then add a Keycloak user by immutable OIDC `sub` through `POST /api/v1/platform/tenants/{tenant_id}/members`. Before that, the user must exist in Keycloak and belong to the `ERP Users` group (or an elevated group that also grants `erp-user`). The creator is automatically assigned the owner membership. Users see their active organizations through `GET /api/v1/me/tenants`.

For every module request, the API gateway verifies the access token and checks the selected `X-Tenant-ID` against Core's membership endpoint using a separate internal service token. A caller cannot access another tenant by changing the header. Membership revocation takes effect on the next request. The internal service token is shared only by Core and the gateway and must be rotated as a deployment secret.

The initial Core schema currently bootstraps with SQLAlchemy `create_all` for the foundation milestone. Before production, replace this with reviewed Alembic migrations and add migration/backup/restore tests.
