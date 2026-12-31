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
    print("PASS: loopback-only staging OIDC redirects, origins, and isolated test-login grant configured")

if __name__ == "__main__":
    main()
