#!/usr/bin/env python3
"""Configure loopback-only OIDC redirects for the isolated ERP staging stack."""
from __future__ import annotations
import argparse, json, urllib.parse, urllib.request, urllib.error
from pathlib import Path

def read_env(path: Path) -> dict[str, str]:
    values = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("\"").strip("\'")
    return values

def call(url: str, *, method="GET", token=None, form=None, payload=None):
    headers = {"Accept": "application/json"}
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            body = response.read()
            return json.loads(body) if body else None
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Keycloak admin API returned HTTP {error.code}") from None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, required=True)
    args = parser.parse_args()
    env = read_env(args.env_file)
    if env.get("ERP_ENV") != "staging":
        raise SystemExit("Refusing to configure OIDC outside ERP_ENV=staging")
    base = env.get("IAM_PUBLIC_URL", "")
    web = env.get("ERP_WEB_ORIGIN", "")
    if base != "http://127.0.0.1:18240" or web != "http://127.0.0.1:18260":
        raise SystemExit("Refusing unexpected or non-loopback staging origins")
    username = env.get("IAM_BOOTSTRAP_ADMIN_USERNAME", "")
    password = env.get("IAM_BOOTSTRAP_ADMIN_PASSWORD", "")
    if not username or not password:
        raise SystemExit("Staging Keycloak bootstrap credentials are missing")
    token_data = call(base + "/realms/master/protocol/openid-connect/token", method="POST", form={
        "grant_type": "password", "client_id": "admin-cli",
        "username": username, "password": password,
    })
    token = (token_data or {}).get("access_token")
    if not token:
        raise SystemExit("Keycloak did not issue a staging admin token")
    root = base + "/admin/realms/statour"
    clients = call(root + "/clients?clientId=erp-web", token=token) or []
    client = next((item for item in clients if item.get("clientId") == "erp-web"), None)
    if not client:
        raise SystemExit("The staging erp-web OIDC client was not imported")
    redirects = set(client.get("redirectUris") or [])
    origins = set(client.get("webOrigins") or [])
    # Imported realms can reference profile/email on a client without importing
    # those scope resources. Keycloak rejects the browser request as invalid_scope.
    scopes = call(root + "/client-scopes", token=token) or []
    scopes_by_name = {item.get("name"): item for item in scopes}
    mapper_specs = {
        "profile": [
            ("given name", "oidc-usermodel-attribute-mapper", {"user.attribute":"firstName","claim.name":"given_name"}),
            ("family name", "oidc-usermodel-attribute-mapper", {"user.attribute":"lastName","claim.name":"family_name"}),
            ("username", "oidc-usermodel-property-mapper", {"user.attribute":"username","claim.name":"preferred_username"}),
        ],
        "email": [
            ("email", "oidc-usermodel-attribute-mapper", {"user.attribute":"email","claim.name":"email"}),
            ("email verified", "oidc-usermodel-property-mapper", {"user.attribute":"emailVerified","claim.name":"email_verified","jsonType.label":"boolean"}),
        ],
    }
    for scope_name, mappers in mapper_specs.items():
        scope = scopes_by_name.get(scope_name)
        if not scope:
            call(root + "/client-scopes", method="POST", token=token, payload={
                "name":scope_name,"description":"Standard OpenID Connect " + scope_name + " claims",
                "protocol":"openid-connect","attributes":{"display.on.consent.screen":"false","include.in.token.scope":"true"}})
            scopes = call(root + "/client-scopes", token=token) or []
            scopes_by_name = {item.get("name"): item for item in scopes}
            scope = scopes_by_name.get(scope_name)
            if not scope:
                raise SystemExit("Keycloak did not create required OIDC scope: " + scope_name)
            for mapper_name, mapper_type, values in mappers:
                config = {"claim.name":values["claim.name"],"jsonType.label":values.get("jsonType.label","String"),
                    "id.token.claim":"true","access.token.claim":"true","userinfo.token.claim":"true",
                    "multivalued":"false","aggregate.attrs":"false",**values}
                call(root + "/client-scopes/" + urllib.parse.quote(scope["id"], safe="") + "/protocol-mappers/models",
                    method="POST", token=token, payload={"name":mapper_name,"protocol":"openid-connect",
                    "protocolMapper":mapper_type,"consentRequired":False,"config":config})
        scope_id = scope["id"]
        client_path = "/clients/" + urllib.parse.quote(client["id"], safe="")
        attached = call(root + client_path + "/default-client-scopes", token=token) or []
        if not any(item.get("id") == scope_id or item.get("name") == scope_name for item in attached):
            call(root + client_path + "/default-client-scopes/" + urllib.parse.quote(scope_id, safe=""),
                method="PUT", token=token)
    # Password grant is enabled only in isolated loopback staging so CI can
    # verify the real login and refresh-token lifecycle without a human browser.
    client["directAccessGrantsEnabled"] = True
    redirects.update({web + "/", web + "/*", "http://localhost:18260/", "http://localhost:18260/*"})
    origins.update({web, "http://localhost:18260"})
    client["redirectUris"] = sorted(redirects)
    client["webOrigins"] = sorted(origins)
    client_url = root + "/clients/" + urllib.parse.quote(client["id"], safe="")
    call(client_url, method="PUT", token=token, payload=client)
    verified = call(root + "/clients?clientId=erp-web", token=token) or []
    current = next((item for item in verified if item.get("clientId") == "erp-web"), {})
    if web + "/*" not in (current.get("redirectUris") or []) or web not in (current.get("webOrigins") or []):
        raise SystemExit("Staging OIDC redirect/origin read-back verification failed")
    if not current.get("directAccessGrantsEnabled"):
        raise SystemExit("Staging OIDC test-login grant was not enabled")
    attached = call(root + "/clients/" + urllib.parse.quote(client["id"], safe="") + "/default-client-scopes", token=token) or []
    if not {"profile","email"}.issubset({item.get("name") for item in attached}):
        raise SystemExit("Required profile/email OIDC scopes are not attached to erp-web")
    print("PASS: loopback-only OIDC redirects, origins, profile/email scopes, and isolated test-login grant configured")

if __name__ == "__main__":
    main()
