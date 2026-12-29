import importlib.machinery
import importlib.util
import json
import stat
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_LOADER = importlib.machinery.SourceFileLoader(
    "pi_launch", str(ROOT / "bin" / "pi-launch")
)
_SPEC = importlib.util.spec_from_loader(_LOADER.name, _LOADER)
pi_launch = importlib.util.module_from_spec(_SPEC)
_LOADER.exec_module(pi_launch)


class ProviderModeTests(unittest.TestCase):
    def test_valid_service_account_and_real_project_select_vertex(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "creds.json"
            path.write_text(
                json.dumps({"private_key": "key", "client_email": "test@example.com"}),
                encoding="utf-8",
            )
            self.assertTrue(pi_launch.validate_gcp_credentials(path))
            self.assertEqual(
                pi_launch.select_provider_mode(path, "my-prod-project"), "vertex"
            )

    def test_valid_user_adc_selects_vertex(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "adc.json"
            path.write_text(
                json.dumps({"refresh_token": "token", "client_id": "client"}),
                encoding="utf-8",
            )
            self.assertTrue(pi_launch.validate_gcp_credentials(path))
            self.assertEqual(
                pi_launch.select_provider_mode(path, "my-prod-project"), "vertex"
            )

    def test_missing_empty_and_malformed_credentials_select_openrouter(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            empty = Path(tmp) / "empty.json"
            malformed = Path(tmp) / "malformed.json"
            empty.write_text("", encoding="utf-8")
            malformed.write_text("{not json", encoding="utf-8")
            for path in (missing, empty, malformed, None):
                with self.subTest(path=path):
                    self.assertFalse(pi_launch.validate_gcp_credentials(path))
                    self.assertEqual(
                        pi_launch.select_provider_mode(path, "my-prod-project"),
                        "openrouter",
                    )

    def test_placeholder_and_missing_project_ids_select_openrouter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "creds.json"
            path.write_text(
                json.dumps({"private_key": "key", "client_email": "test@example.com"}),
                encoding="utf-8",
            )
            for project in (None, "", "  ", "your-gcp-project-id"):
                with self.subTest(project=project):
                    self.assertFalse(pi_launch.is_real_gcp_project(project))
                    self.assertEqual(
                        pi_launch.select_provider_mode(path, project), "openrouter"
                    )

    def test_is_real_gcp_project(self):
        self.assertTrue(pi_launch.is_real_gcp_project("real-project"))
        self.assertFalse(pi_launch.is_real_gcp_project("your-gcp-project-id"))


class OpenRouterKeyTests(unittest.TestCase):
    def test_key_resolution_prefers_host_environment(self):
        self.assertEqual(
            pi_launch.resolve_openrouter_api_key(
                environ={"OPENROUTER_API_KEY": "host-key"},
                env_vars={"OPENROUTER_API_KEY": "file-key"},
            ),
            "host-key",
        )

    def test_key_resolution_falls_back_to_env_file(self):
        self.assertEqual(
            pi_launch.resolve_openrouter_api_key(
                environ={}, env_vars={"OPENROUTER_API_KEY": "file-key"}
            ),
            "file-key",
        )
        self.assertEqual(
            pi_launch.resolve_openrouter_api_key(
                environ={"OPENROUTER_API_KEY": "host-key"}, env_vars={}
            ),
            "host-key",
        )

    def test_empty_host_key_uses_non_empty_env_file_value(self):
        self.assertEqual(
            pi_launch.resolve_openrouter_api_key(
                environ={"OPENROUTER_API_KEY": ""},
                env_vars={"OPENROUTER_API_KEY": "file-key"},
            ),
            "file-key",
        )
        self.assertIsNone(pi_launch.resolve_openrouter_api_key(environ={}, env_vars={}))

    def test_filter_forwarded_env_strips_handled_and_inactive_provider_keys(self):
        env_vars = {
            "OPENROUTER_API_KEY": "file-key",
            "GOOGLE_APPLICATION_CREDENTIALS": "/host/creds.json",
            "GOOGLE_CLOUD_PROJECT": "project",
            "GOOGLE_CLOUD_LOCATION": "us-central1",
            "CLOUD_ML_REGION": "us-central1",
            "OTHER_VALUE": "keep",
        }
        self.assertEqual(
            pi_launch.filter_forwarded_env(env_vars, "openrouter"),
            {"OTHER_VALUE": "keep"},
        )
        self.assertEqual(
            pi_launch.filter_forwarded_env(env_vars, "vertex"),
            {
                "GOOGLE_APPLICATION_CREDENTIALS": "/host/creds.json",
                "GOOGLE_CLOUD_PROJECT": "project",
                "GOOGLE_CLOUD_LOCATION": "us-central1",
                "CLOUD_ML_REGION": "us-central1",
                "OTHER_VALUE": "keep",
            },
        )


class ProjectModelsTests(unittest.TestCase):
    def test_is_vertex_only_models_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vertex_only = root / "vertex.json"
            mixed = root / "mixed.json"
            invalid = root / "invalid.json"
            missing = root / "missing.json"
            vertex_only.write_text(
                json.dumps({"providers": {"google-vertex": {"models": []}}}),
                encoding="utf-8",
            )
            mixed.write_text(
                json.dumps(
                    {
                        "providers": {
                            "google-vertex": {"models": []},
                            "openrouter": {"models": []},
                        }
                    }
                ),
                encoding="utf-8",
            )
            invalid.write_text("{not json", encoding="utf-8")

            self.assertTrue(pi_launch.is_vertex_only_models_json(vertex_only))
            self.assertFalse(pi_launch.is_vertex_only_models_json(mixed))
            self.assertFalse(pi_launch.is_vertex_only_models_json(invalid))
            self.assertFalse(pi_launch.is_vertex_only_models_json(missing))

            self.assertFalse(
                pi_launch.should_mount_project_models(vertex_only, "openrouter")
            )
            self.assertTrue(
                pi_launch.should_mount_project_models(vertex_only, "vertex")
            )
            self.assertTrue(pi_launch.should_mount_project_models(mixed, "openrouter"))
            self.assertFalse(
                pi_launch.should_mount_project_models(missing, "openrouter")
            )


class RuntimeConfigTests(unittest.TestCase):
    def test_generate_runtime_configs_for_vertex_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = pi_launch.generate_runtime_configs(Path(tmp), "vertex")
            self.assertEqual(
                json.loads(paths["auth"].read_text(encoding="utf-8")),
                {
                    "google-vertex": {
                        "type": "api_key",
                        "key": "gcp-vertex-credentials",
                    }
                },
            )
            self.assertEqual(
                stat.S_IMODE(paths["auth"].stat().st_mode),
                0o600,
            )
            self.assertEqual(
                json.loads(paths["blackhole"].read_text(encoding="utf-8")),
                pi_launch.VERTEX_BLACKHOLE_CONFIG,
            )
            self.assertEqual(
                json.loads(paths["web_search"].read_text(encoding="utf-8")),
                {
                    "fetch": {
                        "answerProvider": "google-vertex",
                        "answerModel": "gemini-3.5-flash-lite",
                    }
                },
            )
            for key in ("blackhole", "web_search"):
                self.assertEqual(
                    stat.S_IMODE(paths[key].stat().st_mode),
                    0o644,
                )

    def test_generate_runtime_configs_for_openrouter_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = pi_launch.generate_runtime_configs(Path(tmp), "openrouter")
            self.assertEqual(json.loads(paths["auth"].read_text(encoding="utf-8")), {})
            blackhole = json.loads(paths["blackhole"].read_text(encoding="utf-8"))
            for key in ("observerModel", "dropperModel"):
                self.assertEqual(blackhole[key]["provider"], "openrouter")
                self.assertEqual(blackhole[key]["id"], "google/gemini-3.5-flash-lite")
                self.assertEqual(blackhole[key]["thinking"], "minimal")
            for key in ("model", "reflectorModel"):
                self.assertEqual(blackhole[key]["provider"], "openrouter")
                self.assertEqual(blackhole[key]["id"], "google/gemini-3.5-flash-lite")
                self.assertEqual(blackhole[key]["thinking"], "low")
            self.assertEqual(blackhole["observerFallbackModels"], [])
            self.assertEqual(blackhole["reflectorFallbackModels"], [])
            self.assertEqual(blackhole["dropperFallbackModels"], [])
            self.assertNotIn("google-vertex", json.dumps(blackhole))
            self.assertEqual(
                json.loads(paths["web_search"].read_text(encoding="utf-8")),
                {
                    "fetch": {
                        "answerProvider": "openrouter",
                        "answerModel": "google/gemini-3.5-flash-lite",
                    }
                },
            )

    def test_build_provider_args_for_vertex_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_configs = pi_launch.generate_runtime_configs(Path(tmp), "vertex")
            gcp_creds = Path("/host/creds.json")
            args = pi_launch.build_provider_args(
                "vertex",
                gcp_creds,
                runtime_configs,
                "openrouter-key",
            )
            self.assertIn(f"{gcp_creds}:/secrets/gcp-credentials.json:ro,z", args)
            self.assertIn(
                "GOOGLE_APPLICATION_CREDENTIALS=/secrets/gcp-credentials.json",
                args,
            )
            self.assertIn(
                f"{runtime_configs['auth']}:/home/pi/.pi/agent/auth.json:ro,z",
                args,
            )
            self.assertIn(
                f"{runtime_configs['blackhole']}:/home/pi/.pi/agent/pi-blackhole/pi-blackhole-config.json:ro,z",
                args,
            )
            self.assertIn(
                f"{runtime_configs['web_search']}:/home/pi/.pi/agent/web-search.json:ro,z",
                args,
            )
            self.assertIn("OPENROUTER_API_KEY=openrouter-key", args)

    def test_build_provider_args_isolates_openrouter_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_configs = pi_launch.generate_runtime_configs(
                Path(tmp), "openrouter"
            )
            with_key = pi_launch.build_provider_args(
                "openrouter",
                None,
                runtime_configs,
                "openrouter-key",
            )
            self.assertNotIn(
                "GOOGLE_APPLICATION_CREDENTIALS=/secrets/gcp-credentials.json",
                with_key,
            )
            self.assertFalse(
                any("/secrets/gcp-credentials.json" in arg for arg in with_key)
            )
            self.assertIn(
                f"{runtime_configs['auth']}:/home/pi/.pi/agent/auth.json:ro,z",
                with_key,
            )
            self.assertIn("OPENROUTER_API_KEY=openrouter-key", with_key)

            without_key = pi_launch.build_provider_args(
                "openrouter",
                None,
                runtime_configs,
                None,
            )
            self.assertNotIn(
                f"{runtime_configs['auth']}:/home/pi/.pi/agent/auth.json:ro,z",
                without_key,
            )
            self.assertFalse(
                any(arg.startswith("OPENROUTER_API_KEY=") for arg in without_key)
            )
            self.assertIn(
                f"{runtime_configs['blackhole']}:/home/pi/.pi/agent/pi-blackhole/pi-blackhole-config.json:ro,z",
                without_key,
            )
            self.assertIn(
                f"{runtime_configs['web_search']}:/home/pi/.pi/agent/web-search.json:ro,z",
                without_key,
            )

    def test_provider_env_and_forwarded_env_do_not_duplicate_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_configs = pi_launch.generate_runtime_configs(
                Path(tmp), "openrouter"
            )
            env_vars = {
                "OPENROUTER_API_KEY": "file-key",
                "GOOGLE_CLOUD_PROJECT": "project",
                "OTHER": "value",
            }
            env_args = []
            for key, value in pi_launch.filter_forwarded_env(
                env_vars, "openrouter"
            ).items():
                env_args += ["-e", f"{key}={value}"]
            args = (
                pi_launch.build_provider_args(
                    "openrouter", None, runtime_configs, "host-key"
                )
                + env_args
            )
            key_entries = [arg for arg in args if arg.startswith("OPENROUTER_API_KEY=")]
            self.assertEqual(key_entries, ["OPENROUTER_API_KEY=host-key"])
            self.assertEqual(
                [arg for arg in args if arg == "GOOGLE_CLOUD_PROJECT=project"], []
            )


class DefaultModelArgsTests(unittest.TestCase):
    def test_openrouter_defaults_are_added_when_not_overridden(self):
        args = pi_launch.apply_default_model_args([], "openrouter", {}, environ={})
        self.assertEqual(
            args,
            [
                "--provider",
                "openrouter",
                "--model",
                pi_launch.FALLBACK_OPENROUTER_MODEL,
            ],
        )

    def test_openrouter_defaults_reuse_configured_openrouter_model(self):
        args = pi_launch.apply_default_model_args(
            [],
            "openrouter",
            {
                "DEFAULT_PROVIDER": "openrouter",
                "DEFAULT_MODEL": "deepseek/deepseek-v4.1-flash",
            },
            environ={},
        )
        self.assertEqual(args[-2:], ["--model", "deepseek/deepseek-v4.1-flash"])
        args = pi_launch.apply_default_model_args(
            [],
            "openrouter",
            {"OPENROUTER_DEFAULT_MODEL": "~deepseek/deepseek-flash-latest"},
            environ={},
        )
        self.assertEqual(args[-1], "~deepseek/deepseek-flash-latest")

    def test_user_model_overrides_are_not_duplicated(self):
        args = pi_launch.apply_default_model_args(
            ["--provider", "openrouter", "--model", "custom/model"],
            "openrouter",
            {},
            environ={},
        )
        self.assertEqual(args, ["--provider", "openrouter", "--model", "custom/model"])
        eq_args = pi_launch.apply_default_model_args(
            ["--provider=anthropic", "--model=claude-sonnet-5.6"],
            "openrouter",
            {},
            environ={},
        )
        self.assertEqual(eq_args, ["--provider=anthropic", "--model=claude-sonnet-5.6"])

    def test_partial_override_adds_only_missing_default(self):
        args = pi_launch.apply_default_model_args(
            ["--model", "custom/model"], "openrouter", {}, environ={}
        )
        self.assertEqual(
            args,
            ["--model", "custom/model", "--provider", "openrouter"],
        )

    def test_vertex_mode_keeps_arguments_unchanged(self):
        args = pi_launch.apply_default_model_args(["--offline"], "vertex", {})
        self.assertEqual(args, ["--offline"])


if __name__ == "__main__":
    unittest.main()
