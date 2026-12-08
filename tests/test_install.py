import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts.install_mod import integrate_plan, install, nodes


class IntegrationTests(unittest.TestCase):
    def fixture(self, root):
        (root / "layouts").mkdir()
        (root / "mods/my-tabs").mkdir(parents=True)
        (root / "mods/my-tabs/main.js").write_text('''
const enabled = [...(shared("workspace.panels") ?? ["files", "changes"]), "artifacts"];
const panelButton = () => {};
view.child(panelButton("artifacts", "Artifacts", "mods/my-tabs/artifact.svg"))
  .when(w?.buttons, el => el);
''')
        layout = {"id": "root", "type": "row", "children": [
            {"id": "tabs", "type": "block", "content": {"mod": "my-tabs"}},
            {"id": "panel", "type": "column", "hidden": True, "children": [
                {"id": "panel-body", "type": "stack", "active": "files", "children": [
                    {"id": name, "type": "block", "content": {"mod": name}} for name in ("files", "changes", "artifacts")]}]},
            {"id": "old-dock", "type": "block", "content": {"mod": "hpc-monitor"}}]}
        source = root / "layouts/personal.json"
        source.write_text(json.dumps(layout))
        return source

    def test_clone_preserves_original_and_existing_panels_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = self.fixture(root)
            original = source.read_bytes()
            plan = integrate_plan(root, "personal")
            with contextlib.redirect_stdout(io.StringIO()):
                install(root / "mods/hpc-monitor", plan)
            self.assertEqual(source.read_bytes(), original)
            stack = next(n for n in nodes(plan["layout"]) if n.get("id") == "panel-body")
            self.assertEqual([c["id"] for c in stack["children"]], ["files", "changes", "artifacts", "hpc-monitor"])
            self.assertEqual(sum(n.get("content", {}).get("mod") == "hpc-monitor" for n in nodes(plan["layout"])), 1)
            self.assertIn('mods/my-tabs-hpc/artifact.svg', plan["tab_text"])
            again = integrate_plan(root, "personal-hpc")
            self.assertEqual(again["name"], "personal-hpc")
            self.assertEqual(again["tab_text"].count('panelButton("hpc-monitor"'), 1)
            self.assertTrue((root / "mods/hpc-monitor/icons/gear.svg").exists())
            self.assertEqual((root / "mods/hpc-monitor/LICENSE").read_bytes(),
                             (Path(__file__).resolve().parents[1] / "LICENSE").read_bytes())

    def test_unsupported_tab_bar_and_name_collision_fail_before_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = self.fixture(root)
            original = source.read_bytes()
            (root / "mods/my-tabs/main.js").write_text("new API not understood")
            with self.assertRaisesRegex(ValueError, "changed"):
                integrate_plan(root, "personal")
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse((root / "layouts/personal-hpc.json").exists())
            (root / "layouts/personal-hpc.json").write_text('{"id":"unrelated"}')
            with self.assertRaisesRegex(ValueError, "unrelated"):
                integrate_plan(root, "personal")

    def test_install_refuses_an_unrelated_existing_mod(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "hpc-monitor"
            dest.mkdir()
            (dest / "main.js").write_text("// another person's mod\n")
            with self.assertRaisesRegex(ValueError, "unrelated"):
                install(dest)
            self.assertEqual((dest / "main.js").read_text(), "// another person's mod\n")

    def test_integration_preserves_existing_monitor_props(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = self.fixture(root)
            data = json.loads(source.read_text())
            data["children"][-1]["content"]["props"] = {"sshConfig": "/example/custom-config"}
            source.write_text(json.dumps(data))
            plan = integrate_plan(root, "personal")
            monitor = next(n for n in nodes(plan["layout"]) if n.get("content", {}).get("mod") == "hpc-monitor")
            self.assertEqual(monitor["content"]["props"], {"sshConfig": "/example/custom-config"})


if __name__ == "__main__":
    unittest.main()
