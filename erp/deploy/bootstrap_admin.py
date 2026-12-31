#!/usr/bin/env python3
"""Idempotently provision a dedicated ERP platform administrator in Keycloak.

The generated credentials are stored only in the root-owned ERP .env file.
They are never printed to stdout or included in exception messages.
"""
from __future__ import annotations

import argparse
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def write_env(path: Path, updates: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    for key, value in updates.items():
        prefix = f"{key}="
        replacement = f"{prefix}{value}"
        for index, line in enumerate(lines):
            if line.startswith(prefix):
                lines[index] = replacement
                break
        else:
            lines.append(replacement)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)


def request_json(
    url: str,
    *,
    method: str = "GET",
    token: str | None = None,
    json_body: Any = None,
    form_body: dict[str, str] | None = None,
) -> Any:
    headers = {"Accept": "application/json"}
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = response.read()
    except urllib.error.HTTPError as error:
        # Never include request bodies or tokens in diagnostics.
        raise RuntimeError(
            f"Keycloak admin API request failed with HTTP {error.code}."
        ) from None
    if not payload:
        return None
    return json.loads(payload.decode("utf-8"))


def bootstrap_admin(env_path: Path, keycloak_url: str) -> str:
    values = read_env(env_path)
    master_username = values.get("IAM_BOOTSTRAP_ADMIN_USERNAME", "")
    master_password = values.get("IAM_BOOTSTRAP_ADMIN_PASSWORD", "")
    if not master_username or not master_password:
        raise RuntimeError("Keycloak master bootstrap credentials are missing from .env.")

    app_username = values.get("IAM_APP_BOOTSTRAP_ADMIN_USERNAME", "")
    app_password = values.get("IAM_APP_BOOTSTRAP_ADMIN_PASSWORD", "")
    if not app_username:
        app_username = f"erp-platform-admin-{secrets.token_hex(4)}"
        app_password = secrets.token_urlsafe(36)
        write_env(env_path, {
            "IAM_APP_BOOTSTRAP_ADMIN_USERNAME": app_username,
            "IAM_APP_BOOTSTRAP_ADMIN_PASSWORD": app_password,
        })
    elif not app_password:
        # Preserve an explicitly configured existing account; never replace its username.
        app_password = ""

    base = keycloak_url.rstrip("/")
    token_response = request_json(
        f"{base}/realms/master/protocol/openid-connect/token",
        method="POST",
        form_body={
            "client_id": "admin-cli",
            "grant_type": "password",
            "username": master_username,
            "password": master_password,
        },
    )
    token = str(token_response.get("access_token", "")) if token_response else ""
    if not token:
        raise RuntimeError("Keycloak did not issue a master-realm admin token.")

    admin_base = f"{base}/admin/realms/statour"
    query = urllib.parse.urlencode({"username": app_username, "exact": "true"})
    users = request_json(f"{admin_base}/users?{query}", token=token) or []
    created = False
    if not users:
        if not app_password:
            if values.get("ERP_PLATFORM_ADMIN_CREATE_IF_MISSING", "").lower() != "true":
                raise RuntimeError("The configured ERP bootstrap account does not exist in Keycloak.")
            app_password = secrets.token_urlsafe(36)
            write_env(env_path, {"IAM_APP_BOOTSTRAP_ADMIN_PASSWORD": app_password})
        request_json(
            f"{admin_base}/users",
            method="POST",
            token=token,
            json_body={
                "username": app_username,
                "enabled": True,
                "emailVerified": True,
                "credentials": [{"type": "password", "value": app_password, "temporary": False}],
            },
        )
        users = request_json(f"{admin_base}/users?{query}", token=token) or []
        created = True
    if not users or not users[0].get("id"):
        raise RuntimeError("Keycloak did not return the ERP bootstrap administrator.")

    user = users[0]
    user_id = str(user["id"])
    if not user.get("enabled", False):
        user["enabled"] = True
        request_json(
            f"{admin_base}/users/{urllib.parse.quote(user_id, safe='')}",
            method="PUT",
            token=token,
            json_body=user,
        )

    role = request_json(
        f"{admin_base}/roles/platform-admin",
        token=token,
    )
    role_id = str(role.get("id", "")) if role else ""
    if not role_id:
        raise RuntimeError("The platform-admin realm role is missing from Keycloak.")
    mappings = request_json(
        f"{admin_base}/users/{urllib.parse.quote(user_id, safe='')}/role-mappings/realm",
        token=token,
    ) or []
    if not any(str(item.get("id", "")) == role_id for item in mappings):
        request_json(
            f"{admin_base}/users/{urllib.parse.quote(user_id, safe='')}/role-mappings/realm",
            method="POST",
            token=token,
            json_body=[role],
        )

    # Grant platform administration to the explicitly configured human operator.
    # Existing passwords are never changed; production creation is disabled by default.
    operator_username = values.get("ERP_PLATFORM_ADMIN_USERNAME", "").strip()
    if operator_username:
        operator_query = urllib.parse.urlencode({"username": operator_username, "exact": "true"})
        operator_users = request_json(f"{admin_base}/users?{operator_query}", token=token) or []
        if not operator_users:
            if values.get("ERP_PLATFORM_ADMIN_CREATE_IF_MISSING", "").lower() != "true":
                raise RuntimeError("The configured ERP operator account was not found in Keycloak.")
            operator_password = values.get("ERP_PLATFORM_ADMIN_PASSWORD", "") or secrets.token_urlsafe(36)
            request_json(
                f"{admin_base}/users", method="POST", token=token,
                json_body={
                    "username": operator_username, "enabled": True, "emailVerified": True,
                    "credentials": [{"type": "password", "value": operator_password, "temporary": False}],
                },
            )
            write_env(env_path, {"ERP_PLATFORM_ADMIN_PASSWORD": operator_password})
            operator_users = request_json(f"{admin_base}/users?{operator_query}", token=token) or []
        if not operator_users or not operator_users[0].get("id"):
            raise RuntimeError("Keycloak did not return the configured ERP operator account.")
        operator = operator_users[0]
        operator_id = str(operator["id"])
        if values.get("ERP_PLATFORM_ADMIN_RESET_PASSWORD", "").lower() == "true":
            if values.get("ERP_ENV") != "staging":
                raise RuntimeError("Refusing to reset the configured operator password outside isolated staging.")
            operator_password = secrets.token_urlsafe(36)
            request_json(
                f"{admin_base}/users/{urllib.parse.quote(operator_id, safe='')}/reset-password",
                method="PUT", token=token,
                json_body={"type": "password", "value": operator_password, "temporary": False},
            )
            write_env(env_path, {"ERP_PLATFORM_ADMIN_PASSWORD": operator_password})
        if not operator.get("enabled", False):
            raise RuntimeError("The configured ERP operator account is disabled in Keycloak.")
        # The isolated staging operator is used by a non-interactive CI login.
        # Complete only this staging account's pending Keycloak setup actions;
        # never rewrite production users' required actions or profile state.
        if values.get("ERP_ENV") == "staging":
            # This is a disposable CI identity, not the human's production profile.
            # Populate the required Keycloak profile fields and clear interactive
            # setup actions so the isolated password-grant smoke test can complete.
            operator["requiredActions"] = []
            operator["emailVerified"] = True
            operator["enabled"] = True
            operator["firstName"] = operator.get("firstName") or operator_username
            operator["lastName"] = operator.get("lastName") or "Staging Operator"
            operator["email"] = operator.get("email") or f"{operator_username}@staging.invalid"
            request_json(
                f"{admin_base}/users/{urllib.parse.quote(operator_id, safe='')}",
                method="PUT", token=token, json_body=operator,
            )
            verified_operator = request_json(
                f"{admin_base}/users/{urllib.parse.quote(operator_id, safe='')}",
                token=token,
            ) or {}
            if verified_operator.get("requiredActions") or not verified_operator.get("emailVerified", False):
                raise RuntimeError("The staging operator still has pending Keycloak account setup actions.")
        operator_mappings = request_json(
            f"{admin_base}/users/{urllib.parse.quote(operator_id, safe='')}/role-mappings/realm",
            token=token,
        ) or []
        if not any(str(item.get("id", "")) == role_id for item in operator_mappings):
            request_json(
                f"{admin_base}/users/{urllib.parse.quote(operator_id, safe='')}/role-mappings/realm",
                method="POST", token=token, json_body=[role],
            )
        write_env(env_path, {"ERP_PLATFORM_ADMIN_SUBJECT": operator_id})

    return "created" if created else "verified"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--keycloak-url", default="http://127.0.0.1:18140")
    args = parser.parse_args()
    state = bootstrap_admin(args.env_file, args.keycloak_url)
    print(
        f"ERP platform administrator {state}; username and password are stored "
        "in the root-owned ERP .env file and were not printed."
    )


if __name__ == "__main__":
    main()
