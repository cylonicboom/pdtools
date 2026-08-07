"""Tests for the project config loader inside ``pdt``.

We import ``pdt`` as a module via importlib (it has no .py extension)
and exercise its config helpers directly.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

_PDT = Path(__file__).resolve().parents[1] / "bin" / "pdt"


def _load_pdt_module():
    """Load ``bin/pdt`` as a module without executing the bottom CLI block.

    The script's top half is import-safe; the very bottom only runs
    under ``__main__``. We invoke it with a benign argv so argparse
    doesn't bail.
    """
    spec = importlib.util.spec_from_loader(
        "pdt_module",
        loader=importlib.machinery.SourceFileLoader("pdt_module", str(_PDT)),
    )
    mod = importlib.util.module_from_spec(spec)
    old_argv = sys.argv
    sys.argv = ["pdt", "build-n64-remote", "--help"]
    try:
        # The script's __main__ guard (`if __name__ == "__main__":`)
        # protects us from the bottom dispatcher firing.
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
    finally:
        sys.argv = old_argv
    return mod


class _BaseConfigTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self._cwd = os.getcwd()
        os.chdir(self.tmp)
        # Snapshot env so we can scrub everything we plant.
        self._env_snapshot = dict(os.environ)
        # Pre-clean any vars our fixtures may set, so "env wins" tests
        # have a clean baseline.
        for k in ("PD", "PDTOOLS", "GEPD_TARGET", "PD_FAKE_VAR"):
            os.environ.pop(k, None)

    def tearDown(self):
        os.chdir(self._cwd)
        self._td.cleanup()
        os.environ.clear()
        os.environ.update(self._env_snapshot)


class ConfigLoaderTests(_BaseConfigTest):

    def test_loads_toml_env_section_into_environ(self):
        (self.tmp / ".pdt.toml").write_text(textwrap.dedent("""
            [env]
            PD = "/opt/perfect-dark"
            GEPD_TARGET = "/opt/1964"
            PD_FAKE_VAR = "hello"
        """).strip(), encoding="utf-8")
        mod = _load_pdt_module()
        # apply_project_config runs at import time using cwd; reload by
        # calling it explicitly so the test is robust to import caching.
        mod.apply_project_config(self.tmp)
        self.assertEqual(os.environ["PD"], "/opt/perfect-dark")
        self.assertEqual(os.environ["GEPD_TARGET"], "/opt/1964")
        self.assertEqual(os.environ["PD_FAKE_VAR"], "hello")

    def test_real_env_wins_over_config(self):
        os.environ["PD_FAKE_VAR"] = "from-shell"
        (self.tmp / ".pdt.toml").write_text(textwrap.dedent("""
            [env]
            PD_FAKE_VAR = "from-config"
        """).strip(), encoding="utf-8")
        mod = _load_pdt_module()
        mod.apply_project_config(self.tmp)
        self.assertEqual(os.environ["PD_FAKE_VAR"], "from-shell")

    def test_loads_json_config(self):
        (self.tmp / ".pdt.json").write_text(json.dumps({
            "env": {"PD_FAKE_VAR": "json-value"},
            "remote-build": {"remote": "linuxbox"},
        }), encoding="utf-8")
        mod = _load_pdt_module()
        mod.apply_project_config(self.tmp)
        self.assertEqual(os.environ["PD_FAKE_VAR"], "json-value")
        self.assertEqual(
            mod.get_project_config().get("remote-build", {}).get("remote"),
            "linuxbox",
        )

    def test_walks_up_to_find_config(self):
        (self.tmp / ".pdt.toml").write_text("[env]\nPD_FAKE_VAR = \"up\"\n",
                                            encoding="utf-8")
        deep = self.tmp / "a" / "b" / "c"
        deep.mkdir(parents=True)
        mod = _load_pdt_module()
        mod.apply_project_config(deep)
        self.assertEqual(os.environ["PD_FAKE_VAR"], "up")

    def test_no_config_returns_none(self):
        mod = _load_pdt_module()
        result = mod.apply_project_config(self.tmp)
        # Could return None (no project config and no ~/.config/pdt.toml)
        # OR a path to the user-level config if the test runner has one
        # installed. Either way, no PD_FAKE_VAR should be set from our
        # scrubbed env.
        self.assertNotIn("PD_FAKE_VAR", os.environ)
        # If a path is returned it must exist.
        if result is not None:
            self.assertTrue(Path(result).is_file())

    def test_invalid_toml_does_not_raise(self):
        (self.tmp / ".pdt.toml").write_text("this is not = valid toml [[",
                                            encoding="utf-8")
        mod = _load_pdt_module()
        # Must not raise; just warns and returns the path.
        result = mod.apply_project_config(self.tmp)
        self.assertIsNotNone(result)
        self.assertEqual(mod.get_project_config(), {})


if __name__ == "__main__":
    unittest.main()
