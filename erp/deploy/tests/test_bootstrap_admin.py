from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from erp.deploy import bootstrap_admin


class FakeResponse:
    def __init__(self, value=None):
        self.payload = b"" if value is None else json.dumps(value).encode("utf-8")

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class BootstrapAdminTests(unittest.TestCase):
    def test_creates_dedicated_admin_and_assigns_platform_role(self):
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text(
                "IAM_BOOTSTRAP_ADMIN_USERNAME=master-admin\n"
                "IAM_BOOTSTRAP_ADMIN_PASSWORD=master-password\n",
                encoding="utf-8",
            )
            responses = [
                FakeResponse({"access_token": "test-token"}),
                FakeResponse([]),
                FakeResponse(),
                FakeResponse([{"id": "user-1", "username": "generated", "enabled": True}]),
                FakeResponse({"id": "role-1", "name": "platform-admin"}),
                FakeResponse([]),
                FakeResponse(),
            ]
            with patch("urllib.request.urlopen", side_effect=responses) as urlopen:
                state = bootstrap_admin.bootstrap_admin(env_path, "http://keycloak.local")

            self.assertEqual(state, "created")
            values = bootstrap_admin.read_env(env_path)
            username = values["IAM_APP_BOOTSTRAP_ADMIN_USERNAME"]
            password = values["IAM_APP_BOOTSTRAP_ADMIN_PASSWORD"]
            self.assertTrue(username.startswith("erp-platform-admin-"))
            self.assertGreaterEqual(len(password), 32)
            self.assertEqual(env_path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(urlopen.call_count, 7)

            create_request = urlopen.call_args_list[2].args[0]
            create_payload = json.loads(create_request.data.decode("utf-8"))
            self.assertEqual(create_payload["username"], username)
            self.assertEqual(create_payload["credentials"][0]["value"], password)

            mapping_request = urlopen.call_args_list[6].args[0]
            mapping_payload = json.loads(mapping_request.data.decode("utf-8"))
            self.assertEqual(mapping_payload[0]["name"], "platform-admin")

    def test_existing_admin_password_is_not_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text(
                "IAM_BOOTSTRAP_ADMIN_USERNAME=master-admin\n"
                "IAM_BOOTSTRAP_ADMIN_PASSWORD=master-password\n"
                "IAM_APP_BOOTSTRAP_ADMIN_USERNAME=erp-platform-admin-existing\n"
                "IAM_APP_BOOTSTRAP_ADMIN_PASSWORD=keep-this-password\n",
                encoding="utf-8",
            )
            responses = [
                FakeResponse({"access_token": "test-token"}),
                FakeResponse([{"id": "user-1", "username": "erp-platform-admin-existing", "enabled": True}]),
                FakeResponse({"id": "role-1", "name": "platform-admin"}),
                FakeResponse([{"id": "role-1", "name": "platform-admin"}]),
            ]
            with patch("urllib.request.urlopen", side_effect=responses) as urlopen:
                state = bootstrap_admin.bootstrap_admin(env_path, "http://keycloak.local")

            self.assertEqual(state, "verified")
            self.assertEqual(urlopen.call_count, 4)
            self.assertEqual(
                bootstrap_admin.read_env(env_path)["IAM_APP_BOOTSTRAP_ADMIN_PASSWORD"],
                "keep-this-password",
            )

    def test_missing_master_credentials_fails_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text("ERP_ENV=production\n", encoding="utf-8")
            with patch("urllib.request.urlopen") as urlopen:
                with self.assertRaisesRegex(RuntimeError, "master bootstrap credentials"):
                    bootstrap_admin.bootstrap_admin(env_path, "http://keycloak.local")
            urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
