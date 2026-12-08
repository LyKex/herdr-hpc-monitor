#!/usr/bin/env python3
"""Install the mod and optionally add it to a cloned Herdr side-panel layout."""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]

def nodes(node):
    yield node
    for child in node.get("children", []):
        yield from nodes(child)


def integrate_plan(app_home, layout_name):
    """Read and validate everything before installing or changing a layout."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", layout_name):
        raise ValueError("Invalid layout name")
    source = app_home / "layouts" / f"{layout_name}.json"
    root = json.loads(source.read_text())
    output_name = layout_name if root.get("cloned_from", {}).get("version") == "hpc-monitor-v1" else layout_name + "-hpc"
    output = app_home / "layouts" / f"{output_name}.json"
    if output.exists() and output != source:
        saved = json.loads(output.read_text())
        if saved.get("cloned_from") != {"name": layout_name, "version": "hpc-monitor-v1"}:
            raise ValueError(f"Refusing to overwrite an unrelated layout: {output}")
    all_nodes = list(nodes(root))
    previous_monitors = [node["content"] for node in all_nodes
                         if node.get("content", {}).get("mod") == "hpc-monitor"]
    if len({json.dumps(content.get("props") or {}, sort_keys=True) for content in previous_monitors}) > 1:
        raise ValueError("Cannot merge HPC panels with different props; choose one configuration first")
    monitor_content = copy.deepcopy(previous_monitors[0]) if previous_monitors else {"mod": "hpc-monitor"}
    stack = next((node for node in all_nodes if node.get("id") == "panel-body"), None)
    tabs = next((node for node in all_nodes if node.get("id") == "tabs"), None)
    if not stack or stack.get("type") != "stack" or not tabs or not tabs.get("content", {}).get("mod"):
        raise ValueError("This layout needs a tabs mod and a panel-body stack; see RECIPE.md for manual integration")
    tab_name = tabs["content"]["mod"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", tab_name):
        raise ValueError("Unsupported tabs mod name")
    tab_source = app_home / "mods" / tab_name
    tab_text = (tab_source / "main.js").read_text()
    tab_target_name = tab_name if root.get("cloned_from", {}).get("version") == "hpc-monitor-v1" else tab_name + "-hpc"
    tab_target = app_home / "mods" / tab_target_name
    marker = "// hpc-monitor integration v1"
    if tab_target != tab_source and tab_target.exists():
        if not (tab_target / ".hpc-monitor-owned").is_file():
            raise ValueError(f"Refusing to overwrite an unrelated mod: {tab_target}")
    if marker not in tab_text:
        pattern = r"(const enabled = )([^;\n]+);"
        if len(re.findall(pattern, tab_text)) != 1 or '.when(w?.buttons,' not in tab_text or 'const panelButton =' not in tab_text:
            raise ValueError("Tabs implementation changed; cannot safely add the HPC toggle automatically")
        tab_text = re.sub(pattern, lambda m: f'{m[1]}[...({m[2]}), "hpc-monitor"];', tab_text)
        tab_text = tab_text.replace('.when(w?.buttons,', '.child(panelButton("hpc-monitor", "HPC", "mods/hpc-monitor/icons/server.svg"))\n      .when(w?.buttons,', 1)
        tab_text = marker + "\n" + tab_text
    tab_text = tab_text.replace(f"mods/{tab_name}/", f"mods/{tab_target_name}/")
    # Remove the previous auto-docked copy, then add one to the existing stack.
    def remove_monitor(node):
        node["children"] = [child for child in node.get("children", [])
                            if child.get("content", {}).get("mod") != "hpc-monitor"]
        for child in node["children"]:
            remove_monitor(child)
        if not node["children"]:
            node.pop("children", None)
    root = copy.deepcopy(root)
    remove_monitor(root)
    all_nodes = list(nodes(root))
    stack = next(node for node in all_nodes if node.get("id") == "panel-body")
    if any(node.get("id") == "hpc-monitor" for node in all_nodes):
        raise ValueError("Layout already has an unrelated hpc-monitor id")
    stack.setdefault("children", []).append({"id": "hpc-monitor", "type": "block", "content": monitor_content})
    for node in all_nodes:
        if node.get("id") == "tabs":
            node["content"]["mod"] = tab_target_name
    if root.get("cloned_from", {}).get("version") != "hpc-monitor-v1":
        root["cloned_from"] = {"name": layout_name, "version": "hpc-monitor-v1"}
    return {"layout": root, "output": output, "name": output_name,
            "tab_source": tab_source, "tab_target": tab_target, "tab_text": tab_text}


def install(dest, plan=None):
    if dest.exists() and any(dest.iterdir()) and not (dest / ".hpc-monitor-owned").is_file():
        # Recognize installations made before ownership markers were added.
        main, model = dest / "main.js", dest / "model.js"
        legacy = (main.is_file() and model.is_file() and (dest / "hpc_monitor/cli.py").is_file()
                  and "export default class HPCMonitor extends View" in main.read_text()
                  and "export function mergeSnapshot" in model.read_text())
        if not legacy:
            raise ValueError(f"Refusing to overwrite an unrelated mod: {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("main.js", "model.js", "mod.json"):
        shutil.copy2(ROOT / "mods/hpc-monitor" / name, dest / name)
    shutil.copy2(ROOT / "LICENSE", dest / "LICENSE")
    shutil.copytree(ROOT / "mods/hpc-monitor/icons", dest / "icons", dirs_exist_ok=True)
    shutil.copytree(ROOT / "hpc_monitor", dest / "hpc_monitor", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (dest / ".hpc-monitor-owned").write_text("v1\n")
    print(f"Installed {dest}")
    if plan:
        target = plan["tab_target"]
        if target != plan["tab_source"]:
            shutil.copytree(plan["tab_source"], target, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("node_modules", "*.d.ts", "jsconfig.json"))
        (target / "main.js").write_text(plan["tab_text"])
        (target / ".hpc-monitor-owned").write_text("v1\n")
        temporary = plan["output"].with_suffix(".json.tmp")
        temporary.write_text(json.dumps(plan["layout"], indent=2) + "\n")
        os.replace(temporary, plan["output"])
        print(f"Integrated HPC beside the existing panels in {plan['output']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, help="Install mod only to this folder")
    parser.add_argument("--app-home", type=Path, default=Path(os.environ.get("HERDR_APP_HOME", str(Path.home() / ".config/herdr-app"))))
    parser.add_argument("--integrate", action="store_true", help="Clone current layout and add an HPC toggle beside Files/Changes")
    parser.add_argument("--layout", help="Source layout (default: active layout)")
    parser.add_argument("--activate", action="store_true", help="Check mods, then switch to the integrated layout")
    args = parser.parse_args()
    if args.activate and not args.integrate:
        parser.error("--activate requires --integrate")
    if args.dest and args.integrate:
        parser.error("Use --app-home, not --dest, with --integrate")
    app_home = args.app_home.expanduser().resolve()
    plan = None
    if args.integrate:
        layout_name = args.layout or json.loads((app_home / "shared.json").read_text()).get("layout", "main")
        plan = integrate_plan(app_home, layout_name)
    dest = args.dest.expanduser().resolve() if args.dest else app_home / "mods/hpc-monitor"
    install(dest, plan)
    if args.activate:
        env = {**os.environ, "HERDR_APP_HOME": str(app_home)}
        for mod in (dest, plan["tab_target"]):
            subprocess.run(["herdr-app", "check", str(mod)], check=True, env=env, timeout=30)
        subprocess.run(["herdr-app", "do", "layout.switch", json.dumps({"name": plan["name"]})], check=True, env=env, timeout=10)
    elif plan:
        print(f"Check both mods, then switch: herdr-app do layout.switch '{{\"name\":\"{plan['name']}\"}}'")


if __name__ == "__main__":
    main()
