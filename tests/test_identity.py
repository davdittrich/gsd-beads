"""gh#40 D8: bd issue identity is bound to one (project, workstream, phase)
scope: keys carry the scope, root keys stay byte-identical, no write touches
another scope's issue, and depends_on resolves like gsd-core. Runs the real
gsd-core CLI and bd; skipped without them, except under CI."""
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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import sync  # noqa: E402
from test_plan_source import GSD_TOOLS, STATE, SUMMARY, plan  # noqa: E402

needs_tools = unittest.skipUnless(
    (GSD_TOOLS.is_file() and shutil.which("bd")) or os.environ.get("CI"), "gsd-core or bd not installed"
)


@needs_tools
class TestIdentity(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="identity-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.planning = self.root / ".planning"
        for scope in ("", "workstreams/w/"):
            self.write(f"{scope}ROADMAP.md", "### Phase 3: X\nGoal.\n### Phase 4: Y\nGoal.\n")
            self.write(f"{scope}STATE.md", STATE)
        subprocess.run(["bd", "init", "--prefix", "t"], cwd=self.root, capture_output=True, check=True, timeout=60)

    def write(self, rel, text):
        path = self.planning / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        prev = Path.cwd()
        os.chdir(self.root)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = sync.main(list(argv))
        finally:
            os.chdir(prev)
        return rc, out.getvalue() + err.getvalue()

    def rows(self, *ids):
        out = subprocess.run(
            ["bd", "list", "--id", ",".join(ids), "--all", "-n", "0", "--json"],
            cwd=self.root, capture_output=True, text=True, check=True, timeout=30,
        ).stdout
        return {r["id"]: r for r in json.loads(out)}

    def ids(self, path):
        text = path.read_text(encoding="utf-8")
        epic = sync.BEADS_EPIC_RE.search(text)
        return (epic.group(1) if epic else None), [m.strip() for m in sync.BEADS_ID_RE.findall(text)]

    def blocks(self, issue_id):
        deps = self.rows(issue_id)[issue_id].get("dependencies") or []
        return {d["depends_on_id"] for d in deps if d.get("type") == "blocks"}

    def bound_ws_plan(self):
        """A root plan synced, and a workstream plan bound to the root's issues
        (what create-issues wrote before scoped keys)."""
        root_plan = self.write("phases/03-x/03-01-PLAN.md", plan("Task A"))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        ws_plan = self.write("workstreams/w/phases/03-x/03-01-PLAN.md", root_plan.read_text(encoding="utf-8"))
        return root_plan, ws_plan

    def test_ws_phase_does_not_adopt_root_issue(self):
        root_plan = self.write("phases/03-x/03-01-PLAN.md", plan("Task A"))
        ws_plan = self.write("workstreams/w/phases/03-x/03-01-PLAN.md", plan("Task A"))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        self.assertEqual(self.run_main("create-issues", str(ws_plan.parent))[0], 0)
        (root_epic, root_tasks), (ws_epic, ws_tasks) = self.ids(root_plan), self.ids(ws_plan)
        self.assertNotEqual(root_epic, ws_epic)
        self.assertTrue(root_tasks and ws_tasks and not set(root_tasks) & set(ws_tasks))
        self.assertIn("gsd-key:ws-w/03-01-t1", self.rows(*ws_tasks)[ws_tasks[0]]["labels"])

    def test_ws_summary_never_closes_root_issue(self):
        root_plan, ws_plan = self.bound_ws_plan()
        epic, (task,) = self.ids(root_plan)
        self.write("workstreams/w/phases/03-x/03-01-SUMMARY.md", SUMMARY)
        self.run_main("close-wave", str(ws_plan.parent), "03-01")
        rc, out = self.run_main("reconcile-stale-closed", str(ws_plan.parent))
        self.assertEqual(rc, 0)
        self.assertEqual(self.rows(task)[task]["status"], "open")
        self.assertIn(task, out)
        subprocess.run(["bd", "close", task], cwd=self.root, capture_output=True, check=True, timeout=30)
        self.write("workstreams/w/phases/03-x/03-VERIFICATION.md", "---\nstatus: passed\n---\n")
        self.run_main("close-phase-epic", str(ws_plan.parent))
        self.assertEqual(self.rows(epic)[epic]["status"], "open")

    def test_unscoped_binding_in_ws_refused_and_reported(self):
        root_plan, ws_plan = self.bound_ws_plan()
        before = ws_plan.read_text(encoding="utf-8")
        rc, out = self.run_main("create-issues", str(ws_plan))
        self.assertNotEqual(rc, 0)
        self.assertEqual(ws_plan.read_text(encoding="utf-8"), before)
        self.assertIn(self.ids(root_plan)[1][0], out)
        state = (self.planning / "workstreams/w/STATE.md").read_text(encoding="utf-8")
        self.assertIn(self.ids(root_plan)[1][0], state)

    def test_root_keys_byte_identical(self):
        task_b = plan("Task B").split("<tasks>\n", 1)[1].replace("</tasks>\n", "")
        one = self.write("phases/03-x/03-01-PLAN.md", plan("Task A").replace("</tasks>\n", task_b + "</tasks>\n"))
        two = self.write("phases/03-x/03-02-slug-PLAN.md", plan("Task C"))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        epic, tasks = self.ids(one)
        tasks += self.ids(two)[1]
        rows = self.rows(epic, *tasks)
        keys = [sorted(x for x in rows[i].get("labels", []) if x.startswith("gsd-key:")) for i in (epic, *tasks)]
        self.assertEqual(keys, [
            ["gsd-key:03-epic"],
            ["gsd-key:03-01-t1", "gsd-key:03-epic"],
            ["gsd-key:03-01-t2", "gsd-key:03-epic"],
            ["gsd-key:03-02-slug-t1", "gsd-key:03-epic"],  # a slug is part of the plan id
        ])

    def test_depends_on_short_and_nested_alias(self):
        first = self.write("phases/03-x/03-01-PLAN.md", plan("First"))
        second = self.write("phases/03-x/03-02-PLAN.md", plan("Second", depends_on=["01"]))
        n1 = self.write("phases/04-y/plans/PLAN-01.md", plan("Nested first"))
        n2 = self.write("phases/04-y/plans/PLAN-02.md", plan("Nested second", depends_on=["plans/plan-01"]))
        self.assertEqual(self.run_main("create-issues", "3")[0], 0)
        self.assertEqual(self.run_main("create-issues", "4")[0], 0)
        for prereq, dependent in ((first, second), (n1, n2)):
            self.assertEqual(self.blocks(self.ids(dependent)[1][0]), {self.ids(prereq)[1][0]})

    def test_depends_on_precedence_matches_gsd_core(self):
        deps = {"03-01": (), "03-01-auth": ("03-01",), "03-02-api": ("03-01-auth",), "03-03": ("03-02",), "03-04": ("03",)}
        for plan_id, dep in deps.items():
            self.write(f"phases/03-x/{plan_id}-PLAN.md", plan(plan_id, depends_on=dep))
        phase = sync.resolve_phase(self.planning / "phases" / "03-x")
        index = sync._gsd(phase.root, None, None, "phase-plan-index", phase.padded)
        wave = {i: int(w) for w, ids in index["waves"].items() for i in ids}
        self.assertEqual(sorted(wave.values()), [1, 2, 3, 4, 5])
        for plan_id, dep in deps.items():
            for token in dep:
                self.assertEqual(wave[plan_id], wave[sync.resolve_dependency(phase, token)] + 1, token)

    def test_ambiguous_depends_on_rejected(self):
        for name in ("03-01-a", "03-01-b"):
            self.write(f"phases/03-x/{name}-PLAN.md", plan(name))
        dependent = self.write("phases/03-x/03-02-PLAN.md", plan("Second", depends_on=["03-01"]))
        before = dependent.read_text(encoding="utf-8")
        rc, out = self.run_main("create-issues", str(dependent))
        self.assertNotEqual(rc, 0)
        self.assertIn("ambiguous", out)
        self.assertEqual(dependent.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
