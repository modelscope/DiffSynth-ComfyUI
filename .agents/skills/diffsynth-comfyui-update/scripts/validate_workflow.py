"""Read-only structural checks for DiffSynth ComfyUI workflow JSON."""
import argparse
import json
from pathlib import Path
import re
import runpy

ROOT = Path(__file__).resolve().parents[4]
REGISTRY = runpy.run_path(str(ROOT / "comfyui_nodes/pipeline_registry.py"), run_name="comfyui_nodes.pipeline_registry")["PIPELINE_REGISTRY"]


def validate(graph, stem):
    errors = []
    nodes = {n["id"]: n for n in graph["nodes"]}
    links = {l[0]: l for l in graph["links"]}
    for name, table in (("node", nodes), ("link", links)):
        if len(table) != len(graph[name+"s"]):
            errors.append(f"{name} ID 重复")
        if graph["last_"+name+"_id"] < max(table, default=0):
            errors.append(f"last_{name}_id 小于最大 ID {max(table)}")
    notes = [n for n in nodes.values() if n["type"] == "MarkdownNote" and n.get("title") == "Getting Started"]
    if len(notes) != 1:
        errors.append("需要一个 Getting Started MarkdownNote")
    else:
        note = notes[0]
        content = note.get("widgets_values", [])
        if (note.get("inputs") or note.get("outputs") or len(content) != 1 or
            "<Display Name>" in content[0] or
            not all(s in content[0] for s in ("DiffSynth-ComfyUI", "Install", "Update", "Restart",
                                             "3. ", "Run", "#installation", "#quick-start"))):
            errors.append("检查提示节点的连线、安装步骤、操作和文档链接")
        size = note["size"]
        bottom = note["pos"][1] + (size["1"] if isinstance(size, dict) else size[1])
        if any(g["bounding"][1] < bottom for g in graph["groups"]):
            errors.append("提示节点应在分组上方")
    boxes = sorted(g["bounding"] for g in graph["groups"])
    if len(boxes) != 4 or any(a[0]+a[2] > b[0] for a,b in zip(boxes,boxes[1:])):
        errors.append("检查四个功能分组的位置")
    for i, src, out, dst, inp, kind in links.values():
        if src not in nodes or dst not in nodes or min(out, inp) < 0:
            errors.append(f"link {i} 无效端点")
            continue
        try:
            a, b = nodes[src]["outputs"][out], nodes[dst]["inputs"][inp]
        except IndexError:
            errors.append(f"link {i} 槽位越界")
            continue
        if i not in (a.get("links") or []) or b.get("link") != i:
            errors.append(f"link {i} 引用不一致")
        if any("*" not in (t, kind) and not set(kind.split(",")).intersection(t.split(","))
               for t in (a["type"], b["type"])):
            errors.append(f"link {i} 类型不一致 {a['type']} {kind} {b['type']}")
    for num, n in nodes.items():
        name = n["type"]
        if name != "MarkdownNote":
            x, y = n["pos"]
            size = n["size"]
            w, h = (size["0"], size["1"]) if isinstance(size, dict) else size
            if not any(a <= x and b <= y and x+w <= a+c and y+h <= b+d for a,b,c,d in boxes):
                errors.append(f"{num} 节点未被分组完整覆盖")
        for j, port in enumerate(n.get("inputs", [])):
            i = port.get("link")
            if i is not None and (i not in links or links[i][3:5] != [num,j]):
                errors.append(f"{num} 输入 {j} 引用错误")
        for j, port in enumerate(n.get("outputs", [])):
            for i in port.get("links") or []:
                if i not in links or links[i][1:3] != [num,j]:
                    errors.append(f"{num} 输出 {j} 引用错误")
        if name in ("SaveImage", "SaveAudio", "SaveVideo") and n["widgets_values"][:1] != ["DiffSynth/"+stem]:
            errors.append(f"{num} 保存路径与文件名不符")
        match = re.fullmatch(r"DiffSynth(.+)(Loader|Inference)", name)
        if match and match[1] not in REGISTRY:
            errors.append(f"{num} 未注册 {name}")
        if match and match[2] == "Inference":
            if not isinstance(n.get("widgets_values"), list) or "widgets_values_named" in n:
                errors.append(f"{num} 请使用原生控件前缀数组")
            if not any(p["name"] == "pipe" and p.get("link") is not None for p in n["inputs"]):
                errors.append(f"{num} 缺少 pipe")
    return errors


def suggest_prefix(values, defaults, locks):
    """Trim only the suffix verified against a fresh frontend node."""
    if not isinstance(defaults, dict) or not isinstance(locks, list):
        raise ValueError("需要前端 defaults 对象和 lock 数组")
    names = list(defaults)
    if len(values) > len(names) or set(locks) - set(names[:len(values)]):
        raise ValueError("数组超长或锁定项缺失，请先核对历史布局")
    end = len(values)
    while end:
        key = names[end - 1]
        value = values[end - 1]
        if key in locks or type(value) is not type(defaults[key]) or value != defaults[key]:
            break
        end -= 1
    return values[:end]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument("--layouts", type=Path, help="单文件逐节点检查，按节点 ID 提供 defaults 和 lock")
    args = p.parse_args()
    if args.layouts and len(args.files) != 1:
        p.error("--layouts 要求指定单个工作流")
    layouts = json.loads(args.layouts.read_text(encoding="utf-8")) if args.layouts else None
    paths = args.files or sorted((ROOT/"example_workflows").glob("*.json"))
    errors = []
    if not args.files:
        index = (ROOT/"README.md").read_text(encoding="utf-8").split("## Workflow Index",1)[1].split("\n## ",1)[0]
        listed = set(re.findall(r"\((example_workflows/[^)]+\.json)\)", index))
        errors.extend("索引差异 "+s for s in sorted(listed ^ {str(f.relative_to(ROOT)) for f in paths}))
    for f in paths:
        try:
            graph = json.loads(f.read_text(encoding="utf-8"))
            errors.extend(f"{f.name}: {e}" for e in validate(graph, f.stem))
            if layouts is not None:
                for n in graph["nodes"]:
                    if n["type"].startswith("DiffSynth") and n["type"].endswith("Inference"):
                        layout = layouts[str(n["id"])]
                        values = n["widgets_values"]
                        prefix = suggest_prefix(values, layout["defaults"], layout["lock"])
                        last = list(layout["defaults"])[len(prefix)-1] if prefix else "-"
                        print(f"{f.name} #{n['id']} {len(values)} -> {len(prefix)}, last={last}")
        except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
            errors.append(f"{f}: {exc}")
    for error in errors:
        print(error)
    print(f"{len(paths)} workflows, {len(errors)} errors")
    raise SystemExit(bool(errors))


if __name__ == "__main__":
    main()
