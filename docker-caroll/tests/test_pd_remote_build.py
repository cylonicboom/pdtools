"""Unit tests for pd_remote_build.

We never spawn ssh/rsync; every external call goes through an injected
runner that records argv and returns canned exit codes.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Make the in-tree library importable.
_HERE = Path(__file__).resolve().parent
_LIB = _HERE.parent / "lib" / "packages" / "python"
sys.path.insert(0, str(_LIB))

import pd_remote_build as prb  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_spec(tmpdir: Path, **overrides):
    src = tmpdir / "src"
    src.mkdir()
    out = tmpdir / "out"
    defaults = dict(
        remote="linuxbox",
        remote_path="/home/catherine/build/foj-n64",
        source=src,
        out_dir=out,
        rom_id="ntsc-final",
        tasklist="foj",
        tag="2026-05-08.00-00-00",
    )
    defaults.update(overrides)
    return prb.RemoteBuildSpec(**defaults)


class RecordingRunner:
    """Fake subprocess.run that just records argv lists."""

    def __init__(self, fail_on=None):
        self.calls = []
        self._fail_on = fail_on or set()

    def __call__(self, argv, **kw):
        argv = list(argv)
        self.calls.append(argv)
        # Pretend ssh/rsync succeed unless the test asked otherwise.
        first = argv[0] if argv else ""
        if first in self._fail_on:
            import subprocess
            raise subprocess.CalledProcessError(1, argv)

        class _CP:  # pragma: no cover - trivial
            returncode = 0
        return _CP()


# ---------------------------------------------------------------------------
# Pure argv-builder tests
# ---------------------------------------------------------------------------


class ArgvBuilderTests(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_rsync_push_includes_default_excludes(self):
        spec = _make_spec(self.tmp)
        argv = prb.build_argv_rsync_push(spec)
        self.assertEqual(argv[:3], ["rsync", "-az", "--delete"])
        # Every default exclude must appear after a --exclude flag.
        for ex in prb.DEFAULT_RSYNC_EXCLUDES:
            self.assertIn(ex, argv,
                          f"rsync push missing default exclude: {ex}")
        # Source must end with a trailing slash (rsync convention) and
        # destination must be HOST:PATH (no trailing slash so the parent
        # mkdir-p target matches and rsync doesn't create a nested dir).
        self.assertEqual(argv[-2], str(spec.source).rstrip("/") + "/")
        self.assertEqual(
            argv[-1],
            f"linuxbox:{spec.remote_path}",
        )

    def test_rsync_push_propagates_extra_ssh_opts_via_dash_e(self):
        spec = _make_spec(self.tmp,
                          extra_ssh_opts=("-o", "ControlPath=/tmp/cm"))
        argv = prb.build_argv_rsync_push(spec)
        self.assertIn("-e", argv)
        # The token after -e is the ssh shell-escaped command. The
        # specific quoting is shlex.quote()-defined; just assert the
        # important tokens survive in order.
        i = argv.index("-e")
        self.assertTrue(argv[i + 1].startswith("ssh "))
        self.assertIn("-o", argv[i + 1])
        self.assertIn("ControlPath=/tmp/cm", argv[i + 1])

    def test_ssh_build_runs_pdt_psake_with_tasklist(self):
        spec = _make_spec(self.tmp)
        argv = prb.build_argv_ssh_build(spec)
        # First two tokens: ssh <host>
        self.assertEqual(argv[0], "ssh")
        self.assertEqual(argv[1], "linuxbox")
        # The remote command must cd into remote_path and invoke pdt
        # psake --tasklist foj.
        remote_sh = argv[-1]
        self.assertIn("cd /home/catherine/build/foj-n64", remote_sh)
        self.assertIn("pdt psake --tasklist foj", remote_sh)
        self.assertIn("set -euo pipefail", remote_sh)

    def test_ssh_build_includes_jobs_when_set(self):
        spec = _make_spec(self.tmp, jobs=8)
        argv = prb.build_argv_ssh_build(spec)
        self.assertIn("--jobs 8", argv[-1])

    def test_ssh_build_omits_jobs_when_unset(self):
        spec = _make_spec(self.tmp, jobs=None)
        argv = prb.build_argv_ssh_build(spec)
        self.assertNotIn("--jobs", argv[-1])

    def test_ssh_build_copies_remote_config_when_set(self):
        spec = _make_spec(self.tmp, remote_config="~/.config/pdt.toml")
        argv = prb.build_argv_ssh_build(spec)
        remote_sh = argv[-1]
        # cp must run before pdt psake.
        cp_idx = remote_sh.find("cp -f")
        psake_idx = remote_sh.find("pdt psake")
        self.assertGreater(cp_idx, 0)
        self.assertGreater(psake_idx, cp_idx)
        self.assertIn("~/.config/pdt.toml", remote_sh)
        self.assertIn("/home/catherine/build/foj-n64/.pdt.toml", remote_sh)

    def test_ssh_build_omits_cp_when_remote_config_unset(self):
        spec = _make_spec(self.tmp, remote_config=None)
        argv = prb.build_argv_ssh_build(spec)
        self.assertNotIn("cp -f", argv[-1])

    def test_ssh_archive_tars_default_artifacts(self):
        spec = _make_spec(self.tmp)
        argv = prb.build_argv_ssh_archive(spec, "TAG1")
        remote_sh = argv[-1]
        self.assertIn(
            "tar czf /tmp/pd-n64-ntsc-final-TAG1.tgz",
            remote_sh,
        )
        self.assertIn("-C /home/catherine/build/foj-n64", remote_sh)
        self.assertIn("build/ntsc-final/pd.z64", remote_sh)
        self.assertIn("build/ntsc-final/mod", remote_sh)

    def test_ssh_archive_honors_custom_artifacts(self):
        spec = _make_spec(self.tmp, artifacts=("build/x.tgz", "build/y/"))
        argv = prb.build_argv_ssh_archive(spec, "T")
        remote_sh = argv[-1]
        self.assertIn("build/x.tgz", remote_sh)
        self.assertIn("build/y/", remote_sh)
        self.assertNotIn("pd.z64", remote_sh)

    def test_rsync_pull_targets_local_out_dir(self):
        spec = _make_spec(self.tmp)
        argv = prb.build_argv_rsync_pull(spec, "TAG2")
        self.assertEqual(argv[0], "rsync")
        self.assertIn(
            "linuxbox:/tmp/pd-n64-ntsc-final-TAG2.tgz",
            argv,
        )
        self.assertEqual(argv[-1], str(spec.out_dir) + "/")

    def test_tarball_name_uses_rom_id_and_tag(self):
        spec = _make_spec(self.tmp, rom_id="ntsc-1.0", tag="abc")
        self.assertEqual(spec.tarball_name(), "pd-n64-ntsc-1.0-abc.tgz")


# ---------------------------------------------------------------------------
# Overlay tests
# ---------------------------------------------------------------------------


class OverlayTests(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.assets = self.tmp / "assets"
        self.assets.mkdir()

    def tearDown(self):
        self._td.cleanup()

    def test_mkdir_step_includes_overlay_subdirs(self):
        ov = prb.Overlay(source=self.assets, dest_subdir="data/foj")
        spec = _make_spec(self.tmp, overlays=(ov,))
        argv = prb.build_argv_ssh_mkdir(spec)
        remote_sh = argv[-1]
        self.assertIn("mkdir -p", remote_sh)
        self.assertIn("/home/catherine/build/foj-n64", remote_sh)
        self.assertIn("/home/catherine/build/foj-n64/data/foj", remote_sh)

    def test_mkdir_step_omits_blank_subdir(self):
        ov = prb.Overlay(source=self.assets, dest_subdir="")
        spec = _make_spec(self.tmp, overlays=(ov,))
        argv = prb.build_argv_ssh_mkdir(spec)
        # Only the base path is mkdir'd; no empty trailing token.
        self.assertEqual(
            argv[-1].count("/home/catherine/build/foj-n64"), 1)

    def test_overlay_rsync_is_additive_no_delete(self):
        ov = prb.Overlay(source=self.assets, dest_subdir="data")
        spec = _make_spec(self.tmp, overlays=(ov,))
        argv = prb.build_argv_rsync_overlay(spec, ov)
        self.assertEqual(argv[0], "rsync")
        self.assertIn("-az", argv)
        self.assertNotIn("--delete", argv)
        self.assertEqual(argv[-2], str(self.assets) + "/")
        self.assertEqual(argv[-1],
                         "linuxbox:/home/catherine/build/foj-n64/data")

    def test_overlay_rsync_to_root_when_no_subdir(self):
        ov = prb.Overlay(source=self.assets)
        spec = _make_spec(self.tmp, overlays=(ov,))
        argv = prb.build_argv_rsync_overlay(spec, ov)
        self.assertEqual(argv[-1], "linuxbox:/home/catherine/build/foj-n64")

    def test_overlay_rsync_honors_per_overlay_excludes(self):
        ov = prb.Overlay(source=self.assets, excludes=(".git", "*.md"))
        spec = _make_spec(self.tmp, overlays=(ov,))
        argv = prb.build_argv_rsync_overlay(spec, ov)
        self.assertIn("--exclude", argv)
        self.assertIn(".git", argv)
        self.assertIn("*.md", argv)

    def test_overlay_rsync_includes_default_excludes(self):
        ov = prb.Overlay(source=self.assets)
        spec = _make_spec(self.tmp, overlays=(ov,))
        argv = prb.build_argv_rsync_overlay(spec, ov)
        for ex in prb.DEFAULT_OVERLAY_EXCLUDES:
            self.assertIn(ex, argv,
                          f"overlay rsync missing default exclude: {ex}")

    def test_run_inserts_overlays_between_push_and_build(self):
        ov1 = prb.Overlay(source=self.assets, dest_subdir="a", stage="pre-build")
        ov2 = prb.Overlay(source=self.assets, dest_subdir="b", stage="pre-build")
        spec = _make_spec(self.tmp, overlays=(ov1, ov2))
        runner = RecordingRunner()
        prb.RemoteBuilder(spec, runner=runner, log=lambda _m: None).run()
        # Order: mkdir(ssh), push(rsync), overlay1(rsync), overlay2(rsync),
        # build(ssh), archive(ssh), pull(rsync) = 7 calls.
        self.assertEqual(len(runner.calls), 7)
        kinds = [c[0] for c in runner.calls]
        self.assertEqual(
            kinds,
            ["ssh", "rsync", "rsync", "rsync", "ssh", "ssh", "rsync"],
        )
        # The two overlay rsyncs are additive (no --delete).
        self.assertNotIn("--delete", runner.calls[2])
        self.assertNotIn("--delete", runner.calls[3])
        # The push rsync still has --delete.
        self.assertIn("--delete", runner.calls[1])

    def test_run_inserts_post_build_overlays_between_build_and_archive(self):
        # Default stage is post-build.
        ov = prb.Overlay(source=self.assets, dest_subdir="build/x/mod")
        spec = _make_spec(self.tmp, overlays=(ov,))
        runner = RecordingRunner()
        prb.RemoteBuilder(spec, runner=runner, log=lambda _m: None).run()
        # Order: mkdir, push, build, overlay, archive, pull = 6
        kinds = [c[0] for c in runner.calls]
        self.assertEqual(
            kinds,
            ["ssh", "rsync", "ssh", "rsync", "ssh", "rsync"],
        )
        # The overlay (call 3) must come *after* the build ssh (call 2)
        # and *before* the archive ssh (call 4).
        self.assertIn("pdt psake", runner.calls[2][-1])
        self.assertNotIn("--delete", runner.calls[3])
        self.assertIn("tar czf", runner.calls[4][-1])

    def test_run_supports_mixed_pre_and_post_build_overlays(self):
        pre = prb.Overlay(source=self.assets, dest_subdir="src-assets",
                          stage="pre-build")
        post = prb.Overlay(source=self.assets, dest_subdir="build/x/mod",
                           stage="post-build")
        spec = _make_spec(self.tmp, overlays=(pre, post))
        runner = RecordingRunner()
        prb.RemoteBuilder(spec, runner=runner, log=lambda _m: None).run()
        # mkdir, push, pre-overlay, build, post-overlay, archive, pull = 7
        kinds = [c[0] for c in runner.calls]
        self.assertEqual(
            kinds,
            ["ssh", "rsync", "rsync", "ssh", "rsync", "ssh", "rsync"],
        )

    def test_run_raises_when_overlay_source_missing(self):
        ov = prb.Overlay(source=self.tmp / "does-not-exist")
        spec = _make_spec(self.tmp, overlays=(ov,))
        runner = RecordingRunner()
        with self.assertRaises(FileNotFoundError):
            prb.RemoteBuilder(spec, runner=runner, log=lambda _m: None).run()
        self.assertEqual(runner.calls, [])

    def test_cli_parse_overlay_source_only(self):
        ov = prb._parse_overlay_arg(str(self.assets))
        self.assertEqual(ov.source, self.assets.resolve())
        self.assertEqual(ov.dest_subdir, "")
        self.assertEqual(ov.stage, "post-build")

    def test_cli_parse_overlay_with_subdir(self):
        ov = prb._parse_overlay_arg(f"{self.assets}:data/foj")
        self.assertEqual(ov.source, self.assets.resolve())
        self.assertEqual(ov.dest_subdir, "data/foj")
        self.assertEqual(ov.stage, "post-build")

    def test_cli_parse_overlay_with_stage(self):
        ov = prb._parse_overlay_arg(f"{self.assets}:data:pre-build")
        self.assertEqual(ov.dest_subdir, "data")
        self.assertEqual(ov.stage, "pre-build")


# ---------------------------------------------------------------------------
# Orchestrator tests
# ---------------------------------------------------------------------------


class RemoteBuilderTests(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_run_executes_four_steps_in_order(self):
        spec = _make_spec(self.tmp)
        runner = RecordingRunner()
        builder = prb.RemoteBuilder(spec, runner=runner, log=lambda _msg: None)
        result = builder.run()

        self.assertEqual(len(runner.calls), 5)
        self.assertEqual(runner.calls[0][0], "ssh")    # mkdir
        self.assertIn("mkdir -p", runner.calls[0][-1])
        self.assertEqual(runner.calls[1][0], "rsync")  # push
        self.assertEqual(runner.calls[2][0], "ssh")    # build
        self.assertEqual(runner.calls[3][0], "ssh")    # archive
        self.assertEqual(runner.calls[4][0], "rsync")  # pull
        self.assertEqual(result.tag, spec.tag)
        self.assertEqual(
            result.tarball_path,
            spec.out_dir / spec.tarball_name(),
        )

    def test_run_skips_pull_when_rsync_back_false(self):
        spec = _make_spec(self.tmp, rsync_back=False)
        runner = RecordingRunner()
        builder = prb.RemoteBuilder(spec, runner=runner, log=lambda _msg: None)
        builder.run()
        self.assertEqual(len(runner.calls), 4)
        # No second rsync (which would be the pull).
        rsync_calls = [c for c in runner.calls if c[0] == "rsync"]
        self.assertEqual(len(rsync_calls), 1)

    def test_run_creates_out_dir(self):
        spec = _make_spec(self.tmp)
        self.assertFalse(spec.out_dir.exists())
        runner = RecordingRunner()
        prb.RemoteBuilder(spec, runner=runner, log=lambda _msg: None).run()
        self.assertTrue(spec.out_dir.is_dir())

    def test_run_raises_when_source_missing(self):
        spec = _make_spec(self.tmp)
        # Remove the source dir we just created.
        spec.source.rmdir()
        runner = RecordingRunner()
        with self.assertRaises(FileNotFoundError):
            prb.RemoteBuilder(spec, runner=runner, log=lambda _msg: None).run()
        self.assertEqual(runner.calls, [])  # no commands executed

    def test_run_propagates_runner_failure(self):
        spec = _make_spec(self.tmp)
        runner = RecordingRunner(fail_on={"ssh"})
        import subprocess
        with self.assertRaises(subprocess.CalledProcessError):
            prb.RemoteBuilder(spec, runner=runner, log=lambda _msg: None).run()
        # First ssh call (mkdir) failed → nothing else ran.
        self.assertEqual(runner.calls[0][0], "ssh")
        self.assertIn("mkdir -p", runner.calls[0][-1])
        self.assertEqual(len(runner.calls), 1)


# ---------------------------------------------------------------------------
# CLI tests
# ---------------------------------------------------------------------------


class CliDryRunTests(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        (self.tmp / "src").mkdir()

    def tearDown(self):
        self._td.cleanup()

    def _run_dry(self, *extra_argv) -> str:
        argv = [
            "--remote", "linuxbox",
            "--remote-path", "/srv/pd-n64",
            "--source", str(self.tmp / "src"),
            "--out", str(self.tmp / "out"),
            "--tag", "FIXED",
            "--dry-run",
        ] + list(extra_argv)
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            rc = prb.cli_main(argv)
        finally:
            sys.stdout = old
        self.assertEqual(rc, 0)
        return buf.getvalue()

    def test_dry_run_emits_four_steps_by_default(self):
        out = self._run_dry()
        lines = [ln for ln in out.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[0].startswith("ssh"))    # mkdir
        self.assertIn("mkdir -p", lines[0])
        self.assertTrue(lines[1].startswith("rsync"))  # push
        self.assertTrue(lines[2].startswith("ssh"))    # build
        self.assertTrue(lines[3].startswith("ssh"))    # archive
        self.assertTrue(lines[4].startswith("rsync"))  # pull

    def test_dry_run_emits_three_steps_with_no_rsync_back(self):
        out = self._run_dry("--no-rsync-back")
        lines = [ln for ln in out.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 4)

    def test_dry_run_includes_tag_in_tarball(self):
        out = self._run_dry()
        self.assertIn("pd-n64-ntsc-final-FIXED.tgz", out)

    def test_dry_run_emits_overlay_step_after_push(self):
        (self.tmp / "fojo-assets").mkdir()
        out = self._run_dry("--overlay", f"{self.tmp / 'fojo-assets'}:data:pre-build")
        lines = [ln for ln in out.splitlines() if ln.strip()]
        # mkdir, push, overlay, build, archive, pull = 6
        self.assertEqual(len(lines), 6)
        self.assertTrue(lines[0].startswith("ssh"))
        self.assertTrue(lines[1].startswith("rsync"))   # push (--delete)
        self.assertIn("--delete", lines[1])
        self.assertTrue(lines[2].startswith("rsync"))   # overlay
        self.assertNotIn("--delete", lines[2])
        self.assertIn("/srv/pd-n64/data", lines[2])
        # And the mkdir step now also creates the overlay subdir.
        self.assertIn("/srv/pd-n64/data", lines[0])

    def test_dry_run_post_build_overlay_runs_between_build_and_archive(self):
        (self.tmp / "fojo-assets").mkdir()
        out = self._run_dry("--overlay", f"{self.tmp / 'fojo-assets'}:build/ntsc-final/mod")
        lines = [ln for ln in out.splitlines() if ln.strip()]
        # mkdir, push, build, overlay, archive, pull = 6
        self.assertEqual(len(lines), 6)
        self.assertIn("pdt psake", lines[2])
        self.assertTrue(lines[3].startswith("rsync"))
        self.assertNotIn("--delete", lines[3])
        self.assertIn("tar czf", lines[4])


if __name__ == "__main__":
    unittest.main()
