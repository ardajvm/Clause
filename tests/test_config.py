"""Unit tests for clause.config."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clause.config import (
    ConfigError,
    get_config_value,
    init_config,
    load_raw_config,
    mask_secret,
    redact_config_dict,
    resolve_runtime_config,
    set_config_value,
    unset_config_value,
)


class TestConfig(unittest.TestCase):
    def test_init_and_set_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.toml"
            init_config(cfg_path)
            self.assertTrue(cfg_path.exists())

            with self.assertRaises(ConfigError):
                init_config(cfg_path, force=False)

            set_config_value(cfg_path, "default_compiler", "llvm")
            set_config_value(cfg_path, "routers.openrouter.api_key", "sk-or-test")
            set_config_value(cfg_path, "max_retries", "4")

            raw = load_raw_config(cfg_path)
            self.assertEqual(raw["default_compiler"], "llvm")
            self.assertEqual(raw["routers"]["openrouter"]["api_key"], "sk-or-test")
            self.assertEqual(raw["max_retries"], 4)

    def test_precedence_cli_over_env_over_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.toml"
            init_config(cfg_path)
            set_config_value(cfg_path, "default_router", "groq")
            set_config_value(cfg_path, "default_compiler", "gcc")
            set_config_value(cfg_path, "routers.groq.api_key", "file-key")
            set_config_value(cfg_path, "routers.openrouter.api_key", "file-or-key")

            env_overrides = {
                "CLAUSE_COMPILER": "llvm",
                "GROQ_API_KEY": "env-groq-key",
            }
            with patch.dict(os.environ, env_overrides, clear=False):
                resolved_env = resolve_runtime_config(config_path=str(cfg_path))
                self.assertEqual(resolved_env.compiler, "llvm")
                self.assertEqual(resolved_env.router, "groq")
                self.assertEqual(resolved_env.api_key, "env-groq-key")

                resolved_cli = resolve_runtime_config(
                    config_path=str(cfg_path),
                    router="openrouter",
                    compiler="gcc",
                    model="custom-model",
                    api_key="cli-key",
                )
                self.assertEqual(resolved_cli.router, "openrouter")
                self.assertEqual(resolved_cli.compiler, "gcc")
                self.assertEqual(resolved_cli.model, "custom-model")
                self.assertEqual(resolved_cli.api_key, "cli-key")

    def test_project_config_profile_get_unset_and_mask(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            global_cfg = root / "global.toml"
            project_dir = root / "proj" / "sub"
            project_dir.mkdir(parents=True)
            project_cfg = root / "proj" / ".clause.toml"

            init_config(global_cfg)
            set_config_value(global_cfg, "routers.groq.api_key", "gsk_1234567890abcd")
            self.assertEqual(get_config_value(global_cfg, "default_compiler"), "gcc")

            set_config_value(project_cfg, "default_compiler", "llvm")
            set_config_value(project_cfg, "profiles.fast.model", "openai/gpt-oss-20b")
            set_config_value(project_cfg, "profiles.fast.temperature", "0.2")

            orig_cwd = os.getcwd()
            try:
                os.chdir(project_dir)
                resolved = resolve_runtime_config(profile="fast")
                with patch.dict(os.environ, {"CLAUSE_CONFIG": str(global_cfg)}, clear=False):
                    resolved = resolve_runtime_config(profile="fast")
                self.assertEqual(resolved.compiler, "llvm")
                self.assertEqual(resolved.model, "openai/gpt-oss-20b")
                self.assertAlmostEqual(resolved.temperature, 0.2)
            finally:
                os.chdir(orig_cwd)

            self.assertTrue(unset_config_value(project_cfg, "profiles.fast.temperature"))
            self.assertFalse(unset_config_value(project_cfg, "profiles.fast.missing"))
            self.assertEqual(mask_secret("gsk_1234567890abcd"), "gsk_...abcd")
            redacted = redact_config_dict(load_raw_config(global_cfg))
            self.assertEqual(redacted["routers"]["groq"]["api_key"], "gsk_...abcd")


if __name__ == "__main__":
    unittest.main()
