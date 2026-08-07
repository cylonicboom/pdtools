"""Unit tests for pd_deploy.

We never spawn tar/rsync; every external call goes through an injected
runner that records argv. Tempdir factory is also injected so the
fixture is fully hermetic.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_LIB = _HERE.parent / "lib" / "packages" / "python"
sys.path.insert(0, str(_LIB))

import pd_deploy as pdd  # noqa: E402


class RecordingRunner:
    def __init__(self, fail_on=None):
        self.calls = []
        self._fail_on = fail_on or set()

    def __call__(self, argv, **kw):
        argv = list(argv)
        self.calls.append(argv)
        if argv and argv[0] in self._fail_on:
            raise __import__("subprocess").CalledProcessError(1, argv)

        class _CP:
            returncode = 0
        return _CP()


def _make_artifact(**overrides):
    defaults = dict(tarball_path="build/ntsc-final/mod", dest_subdir="")
    defaults.update(overrides)
    return pdd.DeployArtifact(**defaults)


def _make_spec(tmp: Path, **overrides):
    install = tmp / "mod_fojo"
    defaults = dict(
        install_dir=install,
        artifacts=(_make_artifact(),),
        source_dir=tmp / "archive",
        tarball=None,
    )
    defaults.update(overrides)
    return pdd.DeploySpec(**defaults)


class TarballSelectionTests(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        (self.tmp / "archive").mkdir()

    def tearDown(self):
        self._td.cleanup()

    def test_pick_latest_by_filename_sort(self):
        archive = self.tmp / "archive"
        for name in (
            "pd-n64-ntsc-final-2026-05-01.00-00-00.tgz",
            "pd-n64-ntsc-final-2026-05-10.21-30-31.tgz",
            "pd-n64-ntsc-final-2026-05-05.12-00-00.tgz",
        ):
            (archive / name).write_bytes(b"")
        picked = pdd.pick_latest_tarball(archive)
        self.assertEqual(picked.name,
                         "pd-n64-ntsc-final-2026-05-10.21-30-31.tgz")

    def test_pick_raises_when_no_tarballs(self):
        with self.assertRaises(FileNotFoundError):
            pdd.pick_latest_tarball(self.tmp / "archive")

    def test_pick_raises_when_source_dir_missing(self):
        with self.assertRaises(FileNotFoundError):
            pdd.pick_latest_tarball(self.tmp / "nope")


class ArgvBuilderTests(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_extract_argv(self):
        argv = pdd.build_argv_extract(Path("/x/y.tgz"), Path("/tmp/T"))
        self.assertEqual(argv, ["tar", "xzf", "/x/y.tgz", "-C", "/tmp/T"])

    def test_rsync_artifact_is_additive_by_default(self):
        spec = _make_spec(self.tmp)
        argv = pdd.build_argv_rsync_artifact(
            spec, spec.artifacts[0], Path("/tmp/T"))
        self.assertEqual(argv[0], "rsync")
        self.assertIn("-a", argv)
        self.assertNotIn("--delete", argv)
        # Source has trailing slash; dst is install_dir with trailing /.
        self.assertEqual(argv[-2],
                         "/tmp/T/build/ntsc-final/mod/")
        self.assertEqual(argv[-1], str(spec.install_dir) + "/")

    def test_rsync_artifact_with_clean_uses_delete(self):
        spec = _make_spec(self.tmp, clean=True)
        argv = pdd.build_argv_rsync_artifact(
            spec, spec.artifacts[0], Path("/tmp/T"))
        self.assertIn("--delete", argv)

    def test_rsync_artifact_dest_subdir(self):
        art = _make_artifact(tarball_path="build/x/pd.z64",
                             dest_subdir="rom")
        spec = _make_spec(self.tmp, artifacts=(art,))
        argv = pdd.build_argv_rsync_artifact(spec, art, Path("/T"))
        self.assertEqual(argv[-1], str(spec.install_dir / "rom") + "/")

    def test_rsync_artifact_includes_default_excludes(self):
        spec = _make_spec(self.tmp)
        argv = pdd.build_argv_rsync_artifact(
            spec, spec.artifacts[0], Path("/T"))
        for ex in pdd.DEFAULT_DEPLOY_EXCLUDES:
            self.assertIn(ex, argv)

    def test_rsync_artifact_honors_per_artifact_excludes(self):
        art = _make_artifact(excludes=(".git", "*.bak"))
        spec = _make_spec(self.tmp, artifacts=(art,))
        argv = pdd.build_argv_rsync_artifact(spec, art, Path("/T"))
        self.assertIn(".git", argv)
        self.assertIn("*.bak", argv)


class DeployerTests(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        (self.tmp / "archive").mkdir()
        (self.tmp / "archive"
              / "pd-n64-ntsc-final-2026-05-10.21-30-31.tgz").write_bytes(b"")

    def tearDown(self):
        self._td.cleanup()

    @contextmanager
    def _fake_tempdir(self):
        d = self.tmp / "tmp-extract"
        d.mkdir(exist_ok=True)
        try:
            yield str(d)
        finally:
            pass  # leave it for inspection

    def _build(self, spec, runner=None):
        return pdd.Deployer(
            spec,
            runner=runner or RecordingRunner(),
            log=lambda _m: None,
            tempdir_factory=lambda: self._fake_tempdir(),
        )

    def test_run_executes_extract_then_one_rsync_per_artifact(self):
        art1 = _make_artifact(tarball_path="build/ntsc-final/mod")
        art2 = _make_artifact(tarball_path="build/ntsc-final/pd.z64",
                              dest_subdir="rom")
        spec = _make_spec(self.tmp, artifacts=(art1, art2))
        runner = RecordingRunner()
        deployer = self._build(spec, runner=runner)
        result = deployer.run()
        self.assertEqual(len(runner.calls), 3)
        self.assertEqual(runner.calls[0][0], "tar")
        self.assertEqual(runner.calls[1][0], "rsync")
        self.assertEqual(runner.calls[2][0], "rsync")
        # Resolved tarball is the newest in source_dir.
        self.assertEqual(
            result.tarball.name,
            "pd-n64-ntsc-final-2026-05-10.21-30-31.tgz")
        # install_dir was created.
        self.assertTrue(spec.install_dir.is_dir())
        # The artifact dest_subdir was also pre-created.
        self.assertTrue((spec.install_dir / "rom").is_dir())

    def test_run_uses_explicit_tarball_when_provided(self):
        tb = self.tmp / "archive" / "explicit.tgz"
        tb.write_bytes(b"")
        spec = _make_spec(self.tmp, tarball=tb)
        runner = RecordingRunner()
        result = self._build(spec, runner=runner).run()
        self.assertEqual(result.tarball, tb)
        self.assertIn(str(tb), runner.calls[0])

    def test_run_raises_when_tarball_missing(self):
        spec = _make_spec(self.tmp, tarball=self.tmp / "nope.tgz")
        with self.assertRaises(FileNotFoundError):
            self._build(spec).run()

    def test_run_raises_when_no_artifacts(self):
        spec = _make_spec(self.tmp, artifacts=())
        with self.assertRaises(ValueError):
            self._build(spec).run()

    def test_run_propagates_runner_failure_on_extract(self):
        spec = _make_spec(self.tmp)
        runner = RecordingRunner(fail_on={"tar"})
        import subprocess
        with self.assertRaises(subprocess.CalledProcessError):
            self._build(spec, runner=runner).run()
        # No rsync should have run.
        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(runner.calls[0][0], "tar")


class CliDryRunTests(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        (self.tmp / "archive").mkdir()
        (self.tmp / "archive"
              / "pd-n64-ntsc-final-2026-05-10.21-30-31.tgz").write_bytes(b"")
        (self.tmp / "install").mkdir()

    def tearDown(self):
        self._td.cleanup()

    def _run(self, *argv) -> str:
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            rc = pdd.cli_main(list(argv))
        finally:
            sys.stdout = old
        self.assertEqual(rc, 0, msg=buf.getvalue())
        return buf.getvalue()

    def test_dry_run_emits_extract_and_one_rsync_per_artifact(self):
        out = self._run(
            "--install-dir", str(self.tmp / "install"),
            "--source-dir", str(self.tmp / "archive"),
            "--artifact", "build/ntsc-final/mod",
            "--artifact", "build/ntsc-final/pd.z64:rom",
            "--dry-run",
        )
        lines = [ln for ln in out.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("tar"))
        # The resolved tarball name appears in the extract line.
        self.assertIn("pd-n64-ntsc-final-2026-05-10.21-30-31.tgz", lines[0])
        self.assertTrue(lines[1].startswith("rsync"))
        self.assertTrue(lines[2].startswith("rsync"))
        self.assertNotIn("--delete", lines[1])

    def test_dry_run_with_clean_includes_delete(self):
        out = self._run(
            "--install-dir", str(self.tmp / "install"),
            "--source-dir", str(self.tmp / "archive"),
            "--artifact", "build/ntsc-final/mod",
            "--clean",
            "--dry-run",
        )
        rsync_line = [ln for ln in out.splitlines() if ln.startswith("rsync")][0]
        self.assertIn("--delete", rsync_line)

    def test_dry_run_with_explicit_from(self):
        tb = self.tmp / "archive" / "pd-n64-ntsc-final-2026-05-10.21-30-31.tgz"
        out = self._run(
            "--install-dir", str(self.tmp / "install"),
            "--from", str(tb),
            "--artifact", "build/ntsc-final/mod",
            "--dry-run",
        )
        self.assertIn(str(tb), out)

    def test_cli_requires_install_dir(self):
        rc = pdd.cli_main([
            "--source-dir", str(self.tmp / "archive"),
            "--artifact", "build/x/mod",
            "--dry-run",
        ])
        self.assertEqual(rc, 2)

    def test_cli_requires_artifact(self):
        rc = pdd.cli_main([
            "--install-dir", str(self.tmp / "install"),
            "--source-dir", str(self.tmp / "archive"),
            "--dry-run",
        ])
        self.assertEqual(rc, 2)

    def test_cli_requires_source_or_from(self):
        rc = pdd.cli_main([
            "--install-dir", str(self.tmp / "install"),
            "--artifact", "build/x/mod",
            "--dry-run",
        ])
        self.assertEqual(rc, 2)

    def test_parse_artifact_with_subdir(self):
        art = pdd._parse_artifact_arg("build/x/pd.z64:rom")
        self.assertEqual(art.tarball_path, "build/x/pd.z64")
        self.assertEqual(art.dest_subdir, "rom")

    def test_parse_artifact_without_subdir(self):
        art = pdd._parse_artifact_arg("build/x/mod")
        self.assertEqual(art.tarball_path, "build/x/mod")
        self.assertEqual(art.dest_subdir, "")


if __name__ == "__main__":
    unittest.main()
