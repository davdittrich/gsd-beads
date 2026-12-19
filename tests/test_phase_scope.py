"""gh#40: every phase verb resolves its phase, scope, config and STATE.md
through gsd-core (`gsd-tools init execute-phase`, `config-get beads.<key>`).
Runs the real gsd-core CLI; skipped without one, except under CI."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import sync  # noqa: E402
from test_plan_source import GSD_TOOLS  # noqa: E402

needs_gsd = unittest.skipUnless(GSD_TOOLS.is_file() or os.environ.get("CI"), "gsd-core not installed")
STATE = "---\nmilestone: v1\n---\n\n### Blockers/Concerns\n"


@needs_gsd
class TestPhaseScope(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="phase-scope-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.planning = self.root / ".planning"

    def write(self, rel, text):
        path = self.planning / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def phase(self, rel):
        path = self.planning / rel
        path.mkdir(parents=True)
        return path

    def run_main(self, *argv, env=None, cwd=None, bd=False):
        out = io.StringIO()
        prev = Path.cwd()
        os.chdir(cwd or self.root)
        try:
            with mock.patch.object(sync, "bd_available", return_value=bd), \
                 mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out):
                rc = sync.main(list(argv))
        finally:
            os.chdir(prev)
        return rc, out.getvalue()

    def test_recall_accepts_phase_number(self):
        phase = self.phase("phases/03-x")
        rc, _ = self.run_main("beads-recall", "3")
        self.assertEqual(rc, 0)
        self.assertTrue((phase / "03-BEADS-RECALL.md").is_file())

    def test_unknown_or_ambiguous_phase_prints_skip_line(self):
        a, b = self.phase("phases/03-a"), self.phase("phases/03-b")
        for number in ("3", "9"):
            rc, out = self.run_main("beads-recall", number)
            self.assertEqual(rc, 0)
            self.assertEqual(len(out.splitlines()), 1, out)
            self.assertIn("skipped", out)
        self.assertEqual(list(a.iterdir()) + list(b.iterdir()), [])

    def test_ship_gate_blocks_ws_enabled_root_disabled(self):
        self.write("config.json", json.dumps({"beads": {"enabled": False}}))
        self.write("workstreams/w/config.json", json.dumps({"beads": {"enabled": True}}))
        phase = self.phase("workstreams/w/phases/03-x")
        rc, _ = self.run_main("ship-gate", str(phase))
        self.assertEqual(rc, 1)

    def test_ws_partial_config_inherits_root_enabled_false(self):
        self.write("config.json", json.dumps({"beads": {"enabled": False}}))
        self.write("workstreams/w/config.json", json.dumps({"beads": {"epic_per": "milestone"}}))
        phase = self.phase("workstreams/w/phases/03-x")
        rc, out = self.run_main("beads-recall", str(phase))
        self.assertEqual(rc, 0)
        self.assertIn("skipped", out)
        self.assertEqual(list(phase.iterdir()), [])

    def test_config_get_failure_blocks_gate(self):
        self.write("config.json", json.dumps({"beads": {"enabled": False}}))
        phase = self.phase("phases/03-x")
        fake = self.root / "rt" / "gsd-core" / "bin" / "gsd-tools.cjs"
        fake.parent.mkdir(parents=True)
        fake.write_text(
            "const a = process.argv.slice(2);\n"
            "if (a[0] === 'config-get') process.exit(1);\n"
            f"const r = require('child_process').spawnSync(process.execPath, [{json.dumps(str(GSD_TOOLS))}, ...a], {{stdio: 'inherit'}});\n"
            "process.exit(r.status);\n",
            encoding="utf-8",
        )
        rc, _ = self.run_main("ship-gate", str(phase), env={"RUNTIME_DIR": str(self.root / "rt")})
        self.assertEqual(rc, 1)

    def only_install_at(self, *parts):
        """Env and a link where gsd-core is found only at root/<parts>/gsd-core."""
        target = self.root.joinpath(*parts, "gsd-core")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(GSD_TOOLS.parent.parent)
        empty = self.root / "empty"
        empty.mkdir()
        homes = ("HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME")
        return {**{k: str(empty) for k in homes}, "PATH": str(Path(shutil.which("node")).parent)}

    def test_locator_finds_project_claude_install(self):
        self.write("config.json", json.dumps({"beads": {"enabled": False}}))
        phase = self.phase("phases/03-x")
        rc, _ = self.run_main("ship-gate", str(phase), env=self.only_install_at(".claude"))
        self.assertEqual(rc, 0)

    def test_locator_matches_installed_preamble(self):
        """sync._gsd_tools_argv picks the gsd-tools the installed ship.md
        preamble picks, at every candidate, as candidates disappear in turn."""
        text = (GSD_TOOLS.parent.parent / "workflows" / "ship.md").read_text(encoding="utf-8")
        line = next(l for l in text.splitlines() if l.startswith("_GSD_SHIM_NAME="))
        script = line[:line.index("GSD_IDENTITY_STATUS=")] + 'echo "$GSD_TOOLS"'
        main, runtime, home = self.root / "main", self.root / "rt", self.root / "home"
        git = ["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(["git", "init", "-q", str(main)], check=True)
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "x"], check=True)
        subprocess.run(git + ["worktree", "add", "-q", str(runtime)], check=True)
        # Every home variable set to its own path; CLAUDE_CONFIG_DIR explicitly,
        # because the installer rewrites its default.
        names = set(re.findall(r"\$\{([A-Z_]+):-", line)) - {"RUNTIME_DIR", "CLAUDE_ENV_FILE"}
        env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "RUNTIME_DIR": str(runtime),
               **{n: str(self.root / "env" / n) for n in names}}
        self.assertIn("CLAUDE_CONFIG_DIR", names)
        homes = re.search(r"_gsd_homes\(\) \{ set -- (.*?); for _h", line).group(1)
        listed = subprocess.run(["bash", "-c", f'set -- {homes}; printf "%s\\n" "$@"'],
                                env=env, capture_output=True, text=True, check=True).stdout.splitlines()
        bases = [base / sub for base in (runtime, main) for sub in ("", ".claude", ".codex")] + list(map(Path, listed))
        for base in bases:
            tools = base / "gsd-core" / "bin" / "gsd-tools.cjs"
            tools.parent.mkdir(parents=True, exist_ok=True)
            tools.touch()
        rounds = 0
        with mock.patch.dict(os.environ, env, clear=True):
            while True:
                sync._gsd_tools_argv.cache_clear()
                shell = subprocess.run(["bash", "-c", script], cwd=runtime, env=env, capture_output=True, text=True)
                try:
                    picked = sync._gsd_tools_argv(runtime)[-1]
                except sync.GsdToolsError:
                    self.assertNotEqual(shell.returncode, 0, shell.stdout)
                    break
                self.assertEqual(shell.stdout.strip(), picked)
                Path(picked).unlink()
                rounds += 1
        self.assertEqual(rounds, len({str(b) for b in bases}))

    def test_locator_starts_at_git_toplevel(self):
        phase = self.phase("phases/03-x")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        env = self.only_install_at()
        (self.root / "sub").mkdir()
        rc, out = self.run_main("beads-recall", "3", env=env, cwd=self.root / "sub")
        self.assertEqual(rc, 0)
        self.assertTrue((phase / "03-BEADS-RECALL.md").is_file(), out)

    def test_ship_recheck_reads_ws_legacy_phases(self):
        self.write("config.json", json.dumps({"beads": {"legacy_phases": ["99"]}}))
        self.write("workstreams/w/config.json", json.dumps({"beads": {"legacy_phases": ["03"]}}))
        phase = self.phase("workstreams/w/phases/03-x")
        rc, out = self.run_main("ship-check", str(phase))
        self.assertEqual((rc, out), (0, ""))

    def test_ship_recheck_reads_ws_ship_gate(self):
        self.write("workstreams/w/config.json", json.dumps({"beads": {"ship_gate": False}}))
        phase = self.phase("workstreams/w/phases/03-x")
        _, out = self.run_main("ship-check", str(phase))
        self.assertNotIn("SHIP BLOCKED: beads reports", out)
        self.assertIn("SHIP BLOCKED: bypass not recorded", out)  # no git repo to amend
        _, out = self.run_main("ship-check", str(self.phase("phases/03-y")))
        self.assertIn("SHIP BLOCKED: beads reports blocking_open=unknown diverged=unknown", out)

    def test_ship_check_unresolved_phase_blocks(self):
        self.phase("phases/03-x")
        rc, out = self.run_main("ship-check", "9")
        self.assertEqual(rc, 1)
        self.assertIn("SHIP BLOCKED", out)

    def test_ship_check_bd_timeout_blocks_or_records_unknown(self):
        phase = self.phase("phases/03-x")
        (phase / "03-01-PLAN.md").write_text(
            "---\nphase: 03-x\nplan: 01\nbeads_epic: ep-1\n---\n\n<tasks>\n</tasks>\n", encoding="utf-8")
        stale = ("---\nphase: 03-x\nepic: ep-1\nopen: 0\nclosed: 0\nblocking_open: 0\ndiverged: 0\n"
                 'generated_from: "bd list"\ngenerated_at: 2026-01-01T00:00:00Z\n---\n')

        def run_bd(argv, timeout=None):
            if argv[:2] == ["bd", "list"]:
                raise subprocess.TimeoutExpired(argv, 1)
            return subprocess.CompletedProcess(argv, 0, "", "")

        def check():
            (phase / "03-BEADS.md").write_text(stale, encoding="utf-8")
            with mock.patch.object(sync, "run_bd", side_effect=run_bd):
                return self.run_main("ship-check", str(phase), bd=True)

        rc, out = check()
        self.assertEqual(rc, 1)
        self.assertIn("SHIP BLOCKED: beads reports blocking_open=unknown diverged=unknown", out)
        git = ["git", "-C", str(self.root)]
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(git + ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        subprocess.run(git + ["config", "user.name", "t"], check=True)
        subprocess.run(git + ["config", "user.email", "t@t"], check=True)
        self.write("config.json", json.dumps({"beads": {"ship_gate": False}}))
        rc, out = check()
        self.assertEqual(rc, 0, out)
        body = subprocess.run(git + ["log", "-1", "--format=%B"], capture_output=True, text=True, check=True).stdout
        self.assertIn("blocking_open=unknown, diverged=unknown", body)

    def test_status_without_arg_prints_usage(self):
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
            self.run_main("status")
        self.assertEqual(cm.exception.code, 2)

    def test_root_dir_under_active_pointer_fails_closed(self):
        # Documented limit: gsd-core has no root override for its stored pointer.
        root = self.phase("phases/03-x")
        self.phase("workstreams/w1/phases/03-y")
        self.write("active-workstream", "w1")
        for verb, expected in (("status", 0), ("ship-gate", 1)):
            err = io.StringIO()  # ship-gate reports on stderr
            with contextlib.redirect_stderr(err):
                rc, out = self.run_main(verb, str(root))
            self.assertEqual(rc, expected)
            self.assertIn("does not round-trip", out + err.getvalue())
        self.assertEqual(list(root.iterdir()), [])

    def test_project_code_dir_resolves(self):
        self.write("config.json", json.dumps({"project_code": "CK"}))
        phase = self.phase("phases/CK-04-four")
        rc, _ = self.run_main("beads-recall", str(phase))
        self.assertEqual(rc, 0)
        self.assertEqual([p.name for p in phase.iterdir()], ["04-BEADS-RECALL.md"])

    def test_project_dir_resolves(self):
        phase = self.phase("P/phases/03-x")
        rc, _ = self.run_main("beads-recall", "3", env={"GSD_PROJECT": "P"})
        self.assertEqual(rc, 0)
        recall = phase / "03-BEADS-RECALL.md"
        self.assertTrue(recall.is_file())
        recall.unlink()
        rc, _ = self.run_main("beads-recall", str(phase))
        self.assertEqual(rc, 0)
        self.assertTrue(recall.is_file())

    def test_project_workstream_dir_resolves(self):
        phase = self.phase("P/workstreams/W/phases/03-x")
        rc, _ = self.run_main("beads-recall", "3", "--ws", "W", env={"GSD_PROJECT": "P"})
        self.assertEqual(rc, 0)
        recall = phase / "03-BEADS-RECALL.md"
        self.assertTrue(recall.is_file())
        recall.unlink()
        rc, _ = self.run_main("beads-recall", str(phase))
        self.assertEqual(rc, 0)
        self.assertTrue(recall.is_file())

    def test_ws_blocker_writes_ws_state(self):
        root_state = self.write("STATE.md", STATE)
        ws_state = self.write("workstreams/w/STATE.md", STATE)
        phase = self.phase("workstreams/w/phases/03-x")
        rc, _ = self.run_main("reconcile-stale-closed", str(phase))
        self.assertEqual(rc, 0)
        self.assertIn("reconcile-stale-closed skipped", ws_state.read_text(encoding="utf-8"))
        self.assertEqual(root_state.read_text(encoding="utf-8"), STATE)


if __name__ == "__main__":
    unittest.main()
