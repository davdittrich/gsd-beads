"""gh#40 D7: plan lists, waves and SUMMARY completion come from gsd-core
(`phase-plan-index`, `phases list`): nested plans/ plans sync, close and
report; superseded plans never count as complete. Runs the real gsd-core CLI
and bd; skipped without them, except under CI."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import sync  # noqa: E402

try:  # the gsd-core sync.py runs: one locator for code and tests
    GSD_TOOLS = Path(sync._gsd_tools_argv(Path.cwd())[-1]).resolve().parent / "gsd-tools.cjs"
except sync.GsdToolsError:
    GSD_TOOLS = Path("/nonexistent/gsd-tools.cjs")
needs_tools = unittest.skipUnless(
    (GSD_TOOLS.is_file() and shutil.which("bd")) or os.environ.get("CI"), "gsd-core or bd not installed"
)
STATE = "---\nmilestone: v1\n---\n\n### Blockers/Concerns\n"


def plan(name, status=None, wave=1, depends_on=()):
    """A one-task PLAN.md; `name` is the task name."""
    head = f"status: {status}\n" if status else ""
    deps = ", ".join(f'"{d}"' for d in depends_on)
    return (
        f"---\n{head}wave: {wave}\ndepends_on: [{deps}]\n---\n\n<objective>\nO.\n</objective>\n\n"
        f'<tasks>\n<task type="auto">\n  <name>{name}</name>\n  <files>src/a.py</files>\n'
        f"  <action>Body of {name}.</action>\n  <verify>true</verify>\n"
        "  <acceptance_criteria>\n    - done\n  </acceptance_criteria>\n"
        "  <done>Done.</done>\n</task>\n</tasks>\n"
    )


SUMMARY = "---\nstatus: complete\n---\n"


@needs_tools
class TestPlanSource(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="plan-source-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.planning = self.root / ".planning"
        self.phase = self.planning / "phases" / "03-x"
        self.phase.mkdir(parents=True)
        (self.planning / "ROADMAP.md").write_text("### Phase 3: X\nGoal.\n", encoding="utf-8")
        (self.planning / "STATE.md").write_text(STATE, encoding="utf-8")

    def write(self, rel, text):
        path = self.phase / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def bd_init(self):
        subprocess.run(["bd", "init", "--prefix", "t"], cwd=self.root, capture_output=True, check=True, timeout=60)

    def bd_status(self, issue_id):
        out = subprocess.run(
            ["bd", "show", issue_id, "--json"], cwd=self.root, capture_output=True, text=True, check=True, timeout=30
        ).stdout
        row = json.loads(out)
        return (row[0] if isinstance(row, list) else row)["status"]

    def run_main(self, *argv):
        out = io.StringIO()
        prev = Path.cwd()
        os.chdir(self.root)
        try:
            with contextlib.redirect_stdout(out):
                rc = sync.main(list(argv))
        finally:
            os.chdir(prev)
        return rc, out.getvalue()

    def task_id(self, path):
        m = sync.BEADS_ID_RE.search(path.read_text(encoding="utf-8"))
        self.assertIsNotNone(m, path)
        return m.group(1).strip()

    def test_nested_plan_syncs_closes_reports(self):
        self.bd_init()
        nested = self.write("plans/PLAN-01.md", plan("Nested task"))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        issue = self.task_id(nested)
        self.write("plans/SUMMARY-01.md", SUMMARY)
        self.assertEqual(self.run_main("reconcile-stale-closed", "3")[0], 0)
        self.assertEqual(self.bd_status(issue), "closed")
        rc, out = self.run_main("status", "3")
        self.assertEqual(rc, 0)
        self.assertIn(f"| {issue} |", out)
        self.assertIn("plans/PLAN-01.md", out)

    def test_wave_close_refreshes_beads_md_for_the_gate(self):
        self.bd_init()
        self.write("03-01-PLAN.md", plan("Only task"))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        self.assertEqual(self.run_main("regenerate-beads-md", "3")[0], 0)
        self.write("03-01-SUMMARY.md", SUMMARY)
        self.run_main("reconcile-stale-closed", "3")
        self.assertEqual(self.run_main("ship-gate", str(self.phase))[0], 0)

    def test_superseded_plan_never_counts_complete(self):
        self.bd_init()
        old = self.write("03-02-PLAN.md", plan("Old task", status="superseded"))
        self.assertEqual(self.run_main("create-issues", str(old))[0], 0)
        issue = self.task_id(old)
        self.write("03-02-SUMMARY.md", SUMMARY)
        self.run_main("reconcile-stale-closed", "3")
        self.run_main("close-wave", "3", "03-02")
        self.assertEqual(self.bd_status(issue), "open")
        self.assertIn("| open | superseded |", self.run_main("status", "3")[1])
        subprocess.run(["bd", "close", issue], cwd=self.root, capture_output=True, check=True, timeout=30)
        self.assertEqual(self.run_main("regenerate-beads-md", "3")[0], 0)  # a human closed it
        self.assertIn("diverged: 0\n", (self.phase / "03-BEADS.md").read_text(encoding="utf-8"))

    def test_superseded_open_child_blocks_epic_close(self):
        self.bd_init()
        live = self.write("03-01-PLAN.md", plan("Live task"))
        old = self.write("03-02-PLAN.md", plan("Old task", status="superseded"))
        self.assertEqual(self.run_main("create-issues", str(old))[0], 0)
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        old_issue = self.task_id(old)
        self.assertEqual(self.bd_status(old_issue), "open")  # the orphan sweep keeps it
        self.write("03-01-SUMMARY.md", SUMMARY)
        self.write("03-02-SUMMARY.md", SUMMARY)
        self.run_main("reconcile-stale-closed", "3")
        self.assertEqual(self.bd_status(self.task_id(live)), "closed")
        self.write("03-VERIFICATION.md", "---\nstatus: passed\n---\n")
        self.run_main("close-phase-epic", "3")
        epic = sync.BEADS_EPIC_RE.search(live.read_text(encoding="utf-8")).group(1)
        self.assertEqual(self.bd_status(old_issue), "open")
        self.assertEqual(self.bd_status(epic), "open")

    def test_phase_sync_never_strips(self):
        self.bd_init()
        first = self.write("03-01-PLAN.md", plan("First task"))
        second = self.write("03-02-PLAN.md", plan("Second task", wave=2, depends_on=["03-01"]))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        for path, name in ((first, "First task"), (second, "Second task")):
            self.task_id(path)
            self.assertIn(f"Body of {name}.", path.read_text(encoding="utf-8"))

    def test_shared_summary_closes_nothing(self):
        self.bd_init()
        alpha = self.write("03-01-alpha-PLAN.md", plan("Alpha task"))
        beta = self.write("03-01-beta-PLAN.md", plan("Beta task"))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        self.write("03-01-SUMMARY.md", SUMMARY)  # gsd-core pairs it with both plans
        out = self.run_main("reconcile-stale-closed", "3")[1]
        self.assertEqual([self.bd_status(self.task_id(p)) for p in (alpha, beta)], ["open", "open"])
        self.assertIn("03-01-alpha closes nothing: 03-01-SUMMARY.md also pairs with another plan", out)

    def test_blocked_summary_names_its_reason(self):
        self.bd_init()
        live = self.write("03-01-PLAN.md", plan("Live task"))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        self.write("03-01-SUMMARY.md", "---\nstatus: blocked\n---\n")
        out = self.run_main("close-wave", "3", "03-01")[1]
        self.assertEqual(self.bd_status(self.task_id(live)), "open")
        self.assertIn("03-01 closes nothing: SUMMARY status is blocked", out)

    def test_has_summary_mismatch_closes_nothing(self):
        self.bd_init()
        live = self.write("03-01-PLAN.md", plan("Live task"))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        self.write("03-01-SUMMARY.md", SUMMARY)
        real = sync._gsd

        def flipped(*args):
            data = real(*args)
            if "phase-plan-index" in args:
                data = {**data, "plans": [{**p, "has_summary": False} for p in data["plans"]]}
            return data

        flipped.cache_clear = real.cache_clear
        with mock.patch.object(sync, "_gsd", flipped):
            out = self.run_main("reconcile-stale-closed", "3")[1]
        self.assertEqual(self.bd_status(self.task_id(live)), "open")
        self.assertIn("03-01 closes nothing: SUMMARY pairing disagrees with gsd-core", out)

    def test_has_summary_without_mirrored_candidate_disagrees(self):
        self.write("03-01-PLAN.md", plan("Live task"))
        real = sync._gsd

        def flipped(*args):
            data = real(*args)
            if "phase-plan-index" in args:
                data = {**data, "plans": [{**p, "has_summary": True} for p in data["plans"]]}
            return data

        sync._clear_memos()
        with mock.patch.object(sync, "_gsd", flipped):
            summaries = sync.resolve_phase(self.phase).summaries()
        self.assertEqual(summaries["03-01"], (None, "SUMMARY pairing disagrees with gsd-core"))

    def test_canonical_plan_id_folds_ascii_only(self):
        # gsd-core's /i regexes have no u flag: U+0130 is not a letter there.
        self.assertEqual(sync._canonical_plan_id("1\u0130-02-01-PLAN.md"), "02-01")

    def test_summary_candidates_parity_with_gsd_core(self):
        layouts = {
            "03-x": {
                "03-01-PLAN.md": True, "03-02-PLAN.md": False, "03-03-slug-PLAN.md": True,
                "plans/PLAN-04.md": True, "plans/PLAN-05.md": False,
                "03-01-SUMMARY.md": None, "03-03-SUMMARY.md": None, "plans/SUMMARY-04.md": None,
            },
            "04-y": {"PLAN.md": True, "SUMMARY.md": None},
            "05-z": {"PLAN.md": True, "PLAN-SUMMARY.md": None},
            "06-w": {"PLAN.md": False},
        }
        seen = []
        for name, files in layouts.items():
            for rel, summarized in files.items():
                path = self.planning / "phases" / name / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(plan("T") if summarized is not None else SUMMARY, encoding="utf-8")
        for name, files in layouts.items():
            sync._gsd.cache_clear()
            phase = sync.resolve_phase(self.planning / "phases" / name)
            index = sync._gsd(phase.root, None, None, "phase-plan-index", phase.padded)["plans"]
            summaries = set(sync._gsd(phase.root, None, None, "phases", "list", "--type", "summaries", "--phase", phase.padded)["files"])
            for plan_id, path in phase.plans().items():
                rel = path.relative_to(phase.dir).as_posix()
                gsd = next(p["has_summary"] for p in index if p["id"] == plan_id)
                mirrored = any(c in summaries for c in sync.summary_candidates(rel))
                self.assertEqual(mirrored, gsd, rel)
                self.assertEqual(mirrored, files[rel], rel)
                seen.append(rel)
        self.assertEqual(len(seen), 8)


if __name__ == "__main__":
    unittest.main()
