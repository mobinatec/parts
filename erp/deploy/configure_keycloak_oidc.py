#!/usr/bin/env python3
"""Idempotently repair the live Keycloak OIDC claims required by the ERP gateway.

Uses the Keycloak Admin REST API over HTTPS. Credentials are prompted interactively
and are never written to disk or printed.
"""
from __future__ import annotations

import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("KEYCLOAK_BASE_URL", "https://identity.partstator.ir").rstrip("/")
REALM = "statour"
CLIENT_ID = "erp-web"


class KeycloakError(RuntimeError):
    pass


def request(path: str, token: str | None = None, method: str = "GET",
            payload=None, form=None):
    url = BASE + path
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:1200]
        raise KeycloakError(f"{method} {path} -> HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise KeycloakError(f"Cannot reach Keycloak at {BASE}: {exc.reason}") from None


def main():
    print(f"Keycloak: {BASE}\nRealm: {REALM}\n")
    username = input("Keycloak administrator username (master realm): ").strip()
    password = getpass.getpass("Administrator password: ")
    if not username or not password:
        raise KeycloakError("Username and password are required.")

    token_data = request(
        "/realms/master/protocol/openid-connect/token",
        method="POST",
        form={"grant_type": "password", "client_id": "admin-cli",
              "username": username, "password": password},
    )
    token = token_data.get("access_token")
    if not token:
        raise KeycloakError("Keycloak did not return an admin access token.")

    root = f"/admin/realms/{REALM}"
    # Verify realm access before making any changes.
    request(root, token)

    scopes = request(root + "/client-scopes", token)
    by_name = {item["name"]: item for item in scopes}

    def ensure_scope(name: str, description: str):
        scope = by_name.get(name)
        if scope is None:
            request(root + "/client-scopes", token, "POST", {
                "name": name, "description": description,
                "protocol": "openid-connect", "attributes": {},
            })
            scopes_now = request(root + "/client-scopes", token)
            scope = next((x for x in scopes_now if x["name"] == name), None)
            if scope is None:
                raise KeycloakError(f"Created scope {name}, but could not read it back.")
            print(f"Created client scope: {name}")
        else:
            print(f"Found client scope: {name}")
        return scope

    basic = ensure_scope(
        "basic", "OpenID Connect basic subject claims required by ERP resource servers"
    )
    audience = ensure_scope(
        "erp-api-audience", "Audience for the ERP API gateway"
    )

    def ensure_mapper(scope, mapper_name, mapper_type, config):
        sid = scope["id"]
        mappers = request(root + f"/client-scopes/{sid}/protocol-mappers/models", token)
        current = next((m for m in mappers if m["name"] == mapper_name), None)
        representation = {
            "name": mapper_name,
            "protocol": "openid-connect",
            "protocolMapper": mapper_type,
            "consentRequired": False,
            "config": config,
        }
        if current:
            representation["id"] = current["id"]
            request(root + f"/client-scopes/{sid}/protocol-mappers/models/{current['id']}",
                    token, "PUT", representation)
            print(f"Updated mapper: {scope['name']}/{mapper_name}")
        else:
            request(root + f"/client-scopes/{sid}/protocol-mappers/models",
                    token, "POST", representation)
            print(f"Created mapper: {scope['name']}/{mapper_name}")

    ensure_mapper(basic, "subject", "oidc-sub-mapper", {
        "access.token.claim": "true",
        "id.token.claim": "true",
        "userinfo.token.claim": "true",
        "introspection.token.claim": "true",
        "lightweight.claim": "true",
    })
    ensure_mapper(basic, "erp-realm-roles", "oidc-usermodel-realm-role-mapper", {
        "claim.name": "realm_access.roles",
        "jsonType.label": "String",
        "multivalued": "true",
        "usermodel.realmRoleMapping.rolePrefix": "",
        "id.token.claim": "false",
        "access.token.claim": "true",
        "userinfo.token.claim": "false",
        "lightweight.claim": "true",
    })
    ensure_mapper(audience, "erp-api-audience", "oidc-audience-mapper", {
        "included.custom.audience": "erp-api",
        "id.token.claim": "false",
        "access.token.claim": "true",
        "lightweight.claim": "true",
    })

    clients = request(root + "/clients?clientId=" + urllib.parse.quote(CLIENT_ID), token)
    client = next((c for c in clients if c.get("clientId") == CLIENT_ID), None)
    if not client:
        raise KeycloakError(f"OIDC client {CLIENT_ID!r} was not found in realm {REALM}.")
    client_uuid = client["id"]

    defaults = request(root + f"/clients/{client_uuid}/default-client-scopes", token)
    default_ids = {s["id"] for s in defaults}
    for scope in (basic, audience):
        if scope["id"] not in default_ids:
            request(root + f"/clients/{client_uuid}/default-client-scopes/{scope['id']}",
                    token, "PUT")
            print(f"Attached default scope: {scope['name']}")
        else:
            print(f"Already default: {scope['name']}")

    # Read back and report only non-sensitive configuration facts.
    final_scopes = request(root + "/client-scopes", token)
    final_by_name = {s["name"]: s for s in final_scopes}
    for scope_name, mapper_name in (("basic", "subject"),
                                    ("erp-api-audience", "erp-api-audience")):
        s = final_by_name[scope_name]
        ms = request(root + f"/client-scopes/{s['id']}/protocol-mappers/models", token)
        m = next(x for x in ms if x["name"] == mapper_name)
        print(f"VERIFY {scope_name}/{mapper_name}: "
              f"access.token.claim={m['config'].get('access.token.claim')} "
              f"lightweight.claim={m['config'].get('lightweight.claim')}")

    # Inspect the effective mapper response for diagnostics, but do not treat
    # its representation as proof that the generated token lacks the claim.
    effective = request(
        root + f"/clients/{client_uuid}/evaluate-scopes/protocol-mappers", token
    )
    mapper_names = [
        str(m.get("name") or m.get("mapperId") or m.get("protocolMapper") or "unnamed")
        for m in effective
    ]
    audience_mapper_listed = any(
        m.get("name") == "erp-api-audience"
        or m.get("config", {}).get("included.custom.audience") == "erp-api"
        for m in effective
    )
    print(f"VERIFY effective mapper endpoint: {len(effective)} mapper(s); "
          f"erp-api mapper listed={audience_mapper_listed}")
    if not audience_mapper_listed:
        print("Effective mapper names returned by Keycloak: " +
              (", ".join(mapper_names[:40]) if mapper_names else "<none>"))

    # Ask Keycloak itself to simulate an access token for mobina using erp-web's
    # effective default scopes. This returns claims as JSON, not a bearer JWT.
    users = request(root + "/users?username=mobina&exact=true", token)
    user = next((u for u in users if u.get("username") == "mobina"), None)
    if not user:
        raise KeycloakError("Keycloak user 'mobina' was not found for token evaluation.")
    sample = request(
        root + f"/clients/{client_uuid}/evaluate-scopes/generate-example-access-token"
        + "?" + urllib.parse.urlencode({"userId": user["id"]}),
        token,
    )
    sample_aud = sample.get("aud")
    audiences = sample_aud if isinstance(sample_aud, list) else [sample_aud]
    if "erp-api" not in audiences:
        raise KeycloakError(
            "Keycloak's simulated erp-web access token still has no erp-api audience. "
            f"Returned aud={sample_aud!r}. No success is claimed; inspect effective "
            "scope evaluation before changing the gateway."
        )
    if not sample.get("sub"):
        raise KeycloakError("Keycloak's simulated access token is missing sub.")
    realm_access = sample.get("realm_access") or {}
    sample_roles = realm_access.get("roles") or []
    required_roles = {"erp-user", "platform-admin"}
    if not required_roles.intersection(sample_roles):
        raise KeycloakError(
            "Keycloak's simulated access token has no ERP authorization role. "
            f"Returned realm_access.roles={sample_roles!r}. Assign erp-user and "
            "platform-admin directly to mobina, then run this script again."
        )
    print("VERIFY generated example token: sub=present aud=erp-api "
          f"required_roles={sorted(required_roles.intersection(sample_roles))}")
    print("\\nSUCCESS: Keycloak configuration and generated token claims are verified.")
    print("Now sign out of ERP, close old ERP tabs, and sign in again.")
    print("Do not remove the recovery administrator until normal admin access is confirmed.")


if __name__ == "__main__":
    try:
        main()
    except (KeycloakError, KeyError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
