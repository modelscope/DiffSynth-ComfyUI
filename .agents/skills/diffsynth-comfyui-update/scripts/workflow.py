"""Build ComfyUI 0.4 drafts. Keep all references in sync when connecting nodes."""
import json
import math


def compact(value, level=0):
    line = json.dumps(value, ensure_ascii=False, allow_nan=False)
    if not isinstance(value, (list, dict)) or not value:
        return line
    if isinstance(value, dict):
        if len(line) <= 200 and ("bounding" in value or
                                all(not isinstance(v, (dict, list)) for v in value.values())):
            return line
        left, right = "{", "}"
        parts = [json.dumps(k) + ": " + compact(v, level + 1) for k, v in value.items()]
    else:
        if len(line) <= 120 and all(not isinstance(v, (dict, list)) for v in value):
            return line
        left, right = "[", "]"
        parts = [compact(v, level + 1) for v in value]
    pad = "\n" + "  " * level
    return left + pad + "  " + ("," + pad + "  ").join(parts) + pad + right


def fields(schema):
    return {**schema["required"], **schema.get("optional", {})}


def inference_prefix(schema, args):
    names = []
    for name, spec in fields(schema).items():
        kind = spec[0]
        opts = spec[1] if len(spec) > 1 else {}
        if opts.get("forceInput") or not (isinstance(kind, (list, tuple)) or
                                         kind in ("STRING", "BOOLEAN", "FLOAT", "INT", "COMBO")):
            continue
        names.append(name)
        if opts.get("control_after_generate"):
            names.append("control_after_generate")
    locked = {k: getattr(args, k) for k in ("prompt", "lyrics", "seed") if getattr(args, k) is not None}
    if "seed" in locked and "control_after_generate" in names:
        locked["control_after_generate"] = "fixed"
    if not isinstance(args.widget_values, dict):
        raise ValueError("--widget-values 必须是对象")
    locked.update(args.widget_values)
    if locked.keys() - set(names):
        raise ValueError(f"未知控件 {locked.keys() - set(names)}")
    defaults = args.widget_defaults
    if defaults is not None and (not isinstance(defaults, dict) or list(defaults) != names):
        raise ValueError(f"请核对前端序列化顺序与节点声明 {names}")
    end = max((names.index(k) + 1 for k in locked), default=0)
    prefix = []
    for name in names[:end]:
        if name not in locked and defaults is None:
            raise ValueError(f"缺少 {name} 占位，请提供有序 --widget-defaults")
        prefix.append(locked[name] if name in locked else defaults[name])
    return prefix


def generate_workflow(meta, args):
    models = args.model_configs
    if not 1 <= len(models) <= 8:
        raise ValueError("MergeModelConfigs 需要 1 到 8 个模型")
    nodes, links, groups = [], [], []
    columns = {}

    def node(kind, x, width, height, inputs=(), outputs=(), values=()):
        y = columns.get(x, 20)
        columns[x] = y + height + (100 if x == 20 else 60)
        item = dict(id=len(nodes)+1, type=kind, pos=[x, y], size={"0": width, "1": height},
                    flags={}, order=len(nodes), mode=0,
                    inputs=[dict(name=k, type=t, link=None) for k, t in inputs],
                    outputs=[dict(name=k, type=t, slot_index=i, links=[]) for i, (k, t) in enumerate(outputs)],
                    properties={"Node name for S&R": kind}, widgets_values=list(values))
        nodes.append(item)
        return item

    def connect(source, target, name, slot=0):
        idx = next(i for i, inp in enumerate(target["inputs"]) if inp["name"] == name)
        inp, out = target["inputs"][idx], source["outputs"][slot]
        if inp["link"] is not None or inp["type"] != out["type"]:
            raise ValueError(f"重复连接或类型不匹配 {name}")
        link = len(links) + 1
        links.append([link, source["id"], slot, target["id"], idx, out["type"]])
        inp["link"] = link
        out["links"].append(link)

    vram, limit, model, batch, pipe = ["DIFFSYNTH_" + t for t in
        ("VRAM_CONFIG", "VRAM_LIMIT", "MODEL_CONFIG", "MODEL_CONFIG_LIST", "PIPE")]
    memory = node("DiffSynthVRAMConfig", 20, 280, 180, outputs=[("vram_config", vram)],
                  values=["cpu", "bfloat16"] * 2 + ["cuda", "bfloat16"] * 2)
    budget = node("DiffSynthVRAMLimit", 20, 240, 100, outputs=[("vram_limit", limit)], values=["cuda", 0.5])

    def config(text, x):
        mid, _, pattern = text.partition("|")
        return node("DiffSynthModelConfig", x, 320, 150,
                    [("vram_config", vram), ("quant_config", "DIFFSYNTH_QUANT_CONFIG")],
                    [("model_config", model)], [mid, pattern])

    configs = [config(text, 420) for text in models]
    merge = node("DiffSynthMergeModelConfigs", 800, 280, 210,
                 [(f"model_config_{i}", model) for i in range(1, 9)], [("model_configs", batch)])
    for i, item in enumerate(configs, 1):
        connect(memory, item, "vram_config")
        connect(item, merge, f"model_config_{i}")
    extra = {}
    loader_fields = fields(meta["loader"])
    for text in args.extra_configs:
        name, value = text.split("|", 1)
        if name in extra or loader_fields[name][0] != model:
            raise ValueError(f"无效独立配置 {name}")
        extra[name] = config(value, 1140)
    prefix = "DiffSynth" + meta["type_name"]
    ports = [(k, s[0]) for k, s in loader_fields.items() if s[0] in (model, batch, limit)]
    loader = node(prefix+"Loader", 1560, 340, 200, ports, [("pipe", pipe)], ["bfloat16", "cuda"])
    connect(merge, loader, "model_configs")
    connect(budget, loader, "vram_limit")
    for name, item in extra.items():
        connect(item, loader, name)

    output = meta["output_type"]
    if output not in ("audio_video", "video", "image", "audio"):
        raise ValueError("请明确 --output-type")
    ports = [(k, s[0]) for k, s in fields(meta["inference"]).items()
             if s[0] in (pipe, "IMAGE", "AUDIO", "*") or len(s) > 1 and s[1].get("forceInput")]
    outputs = [("video", "IMAGE"), ("audio", "AUDIO")] if output == "audio_video" else [
        (output, "AUDIO" if output == "audio" else "IMAGE")]
    infer = node(prefix+"Inference", 2000, 380, 420, ports, outputs, inference_prefix(meta["inference"], args))
    connect(loader, infer, "pipe")
    path = "DiffSynth/" + args.generate_workflow.stem
    if output in ("video", "audio_video"):
        if not args.fps or not math.isfinite(args.fps) or args.fps <= 0:
            raise ValueError("请根据示例提供 --fps")
        video = node("CreateVideo", 2440, 300, 200,
                     [("images", "IMAGE"), ("fps", "FLOAT"), ("audio", "AUDIO"),
                      ("bit_depth", "COMBO"), ("color_space", "COMBO")],
                     [("video", "VIDEO")], [args.fps, "auto", "sRGB"])
        connect(infer, video, "images")
        if output == "audio_video":
            connect(infer, video, "audio", 1)
        save = node("SaveVideo", 2440, 340, 120, [("video", "VIDEO")], values=[path, "auto", {"codec":"auto"}])
        connect(video, save, "video")
    else:
        name = "images" if output == "image" else "audio"
        save = node("Save"+output.title(), 2440, 300, 140, [(name, output.upper())], values=[path])
        connect(infer, save, name)

    action = args.instructions
    if not action and "prompt" in fields(meta["inference"]) and "lyrics" not in fields(meta["inference"]):
        action = f'Enter a prompt in the **{meta["display_name"]} Inference** node and click **Run**.'
    if not action or "Run" not in action or "<Display Name>" in action:
        raise ValueError("请用 --instructions 指明实际输入和 Run 操作")
    url = "https://github.com/modelscope/DiffSynth-ComfyUI"
    body = ("## This workflow requires the **DiffSynth-ComfyUI** custom node pack.\n\n"
            " 1. Open ComfyUI Manager, search for **DiffSynth-ComfyUI**, and click **Install** or **Update**.\n"
            " 2. Restart ComfyUI and reopen this workflow.\n"
            f" 3. {action}\n\n### [Installation guide]({url}#installation) · [Quick start]({url}#quick-start)")
    width, height = (600, 170) if not args.instructions else (700, max(285, 170 + 22 * sum(
        max(1, math.ceil(len(line)/80)) for line in action.splitlines())))
    for item in nodes:
        item["pos"][1] += height + 120
    for x, stop, title, color in [(20, 420, "VRAM/Quantization Config", "#88aACC"),
            (420, 1560, "Model Config", "#CC88AA"), (1560, 2000, "Loader", "#aACC88"),
            (2000, 3000, "Inference", "#CCAA88")]:
        members = [n for n in nodes if x <= n["pos"][0] < stop]
        right, bottom = [max(n["pos"][i]+n["size"][str(i)] for n in members) for i in (0, 1)]
        top = height + 50
        groups.append(dict(title=title, bounding=[x-20, top, right-x+40, bottom-top+20], color=color, font_size=24))
    note = node("MarkdownNote", 20, width, height, values=[body])
    note.update(pos=[20, 0], size=[width, height], title="Getting Started", properties={},
                color="#354d69", bgcolor="#1d2a3a")
    nodes.insert(0, nodes.pop())
    return dict(last_node_id=len(nodes), last_link_id=len(links), nodes=nodes, links=links,
                groups=groups, config={}, extra={}, version=0.4)
