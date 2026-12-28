"""Inspect source without imports, or build a draft from actual ComfyUI node schemas."""
import argparse
import ast
import json
from pathlib import Path
import sys

from workflow import generate_workflow, compact
from validate_workflow import ROOT, REGISTRY, validate


def analyze_pipeline(path, type_name, class_name):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    classes = {c.name: c for c in ast.walk(tree) if isinstance(c, ast.ClassDef)}
    if type_name in REGISTRY:
        class_name = class_name or REGISTRY[type_name].pipeline_class_path.split(".")[-1]
    candidates = [c for c in classes if c.endswith("Pipeline")]
    if not class_name and len(candidates) == 1:
        class_name = candidates[0]
    if class_name not in classes:
        raise ValueError(f"请指定文件内的 --class-name，可选 {candidates}")
    cls = classes[class_name]
    matches = [k for k, m in REGISTRY.items() if m.pipeline_class_path.split(".")[-1] == cls.name]
    key = type_name or (matches[0] if len(matches) == 1 else cls.name.removesuffix("Pipeline"))
    methods = {m.name: ast.unparse(m.args) for m in cls.body
               if isinstance(m, ast.FunctionDef) and m.name in ("__call__", "from_pretrained")}
    return key, {"class": cls.name, "bases": [ast.unparse(b) for b in cls.bases],
                 "local_signatures_only": methods}


def node_schemas(key, object_info):
    names = [f"DiffSynth{key}{suffix}" for suffix in ("Loader", "Inference")]
    if object_info:
        info = json.loads(object_info.read_text(encoding="utf-8"))
        return [info[name]["input"] for name in names]
    sys.path.insert(0, str(ROOT))
    import comfyui_nodes as plugin
    if Path(plugin.__file__).resolve().parent != ROOT / "comfyui_nodes":
        raise ValueError("加载了另一份插件，请检查 PYTHONPATH")
    for name in names:
        if name not in plugin.NODE_DISPLAY_NAME_MAPPINGS:
            raise ValueError(f"{name} 注册失败，请检查 Skipping 日志或提供 --object-info")
    return [plugin.NODE_CLASS_MAPPINGS[name].INPUT_TYPES() for name in names]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pipeline_file", nargs="?", type=Path)
    p.add_argument("--type-name")
    p.add_argument("--class-name")
    p.add_argument("--display-name")
    p.add_argument("--output-type", choices=["image", "audio", "video", "audio_video"])
    p.add_argument("--json", action="store_true", help="以紧凑 JSON 输出分析结果")
    p.add_argument("--runtime", action="store_true")
    p.add_argument("--object-info", type=Path, help="目标 ComfyUI /object_info JSON 导出")
    p.add_argument("--generate-workflow", type=Path)
    p.add_argument("--model-configs", nargs="+", default=[])
    p.add_argument("--extra-configs", nargs="+", default=[])
    p.add_argument("--workflow-name")
    p.add_argument("--prompt")
    p.add_argument("--lyrics")
    p.add_argument("--seed", type=int)
    p.add_argument("--fps", type=float)
    p.add_argument("--instructions", help="Getting Started 第三步，含 Run")
    p.add_argument("--widget-defaults", type=json.loads)
    p.add_argument("--widget-values", type=json.loads, default={})
    args = p.parse_args()
    key, result = args.type_name, {}
    if args.pipeline_file:
        key, result = analyze_pipeline(args.pipeline_file, key, args.class_name)
    if not key:
        p.error("请指定 pipeline_file 或 --type-name")
    meta = REGISTRY.get(key)
    if meta and args.output_type and meta.output_type != args.output_type:
        p.error("--output-type 与注册表冲突")
    result.update(type_name=key, output_type=meta.output_type if meta else args.output_type,
                  display_name=args.display_name or (meta.display_name if meta else key))
    if meta:
        result.update(class_path=meta.pipeline_class_path, audio_sample_rate=meta.audio_sample_rate)
    if args.runtime or args.object_info or args.generate_workflow:
        result["loader"], result["inference"] = node_schemas(key, args.object_info)
    if args.generate_workflow:
        if not meta:
            p.error("请先注册目标 Pipeline，再生成工作流")
        if args.workflow_name and args.workflow_name != args.generate_workflow.stem:
            p.error("--workflow-name 必须匹配输出文件名")
        graph = generate_workflow(result, args)
        errors = validate(graph, args.generate_workflow.stem)
        if errors:
            p.error(str(errors))
        with args.generate_workflow.open("x", encoding="utf-8") as f:
            f.write(compact(graph) + "\n")
        print("草稿已生成。请补齐媒体输入和特殊配置，核对提示、控件和前端导出。")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=None if args.json else 2, default=str))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, ImportError) as exc:
        sys.exit(f"分析失败: {exc}")
