---
name: diffsynth-comfyui-update
description: 当 DiffSynth-Studio 新增 Pipeline 或推理示例脚本时，将对应的推理能力接入 DiffSynth-ComfyUI。为新 Pipeline 注册 Loader 和 Inference 节点，为已有 Pipeline 的新推理脚本复用现有节点，根据脚本中的模型配置、输入输出和关键推理参数创建或更新 ComfyUI 工作流，并验证工作流、更新 README 索引。
---

# 将 DiffSynth-Studio 的新模型与推理示例接入 ComfyUI

以用户指定的版本、模型和任务为准。先确定 Studio 示例，再确认插件节点，最后按脚本逐个建图和验收。一个 Pipeline 可以对应多个工作流。

- **新增模型或推理脚本**。执行第 1–5 节。多个脚本共用一个类时只做一次注册检查，每个任务和变体分别建图。
- **修改已有工作流**。记录第 1.1 节基线，核实对应示例和实际节点，按第 4 节局部修改，再执行第 5 节。保留用户改动和无关布局。
- **仅精简 Inference**。记录基线，核对第 3.3 节的实际接口，按第 4.2 节确定控件顺序，再按第 4.7 节逐节点裁剪并执行第 5 节的相关验证。只改已确认的数组。
- **仅分析**。只读检查，报告覆盖情况、缺口和证据，不同步工作区或写入模板。

## 1. 准备源码并确定比较范围

### 1.1 记录插件基线

从包含本 Skill 的 **DiffSynth-ComfyUI 根目录**运行以下 Bash 命令。后续步骤沿用这些变量。使用目标 ComfyUI 的 Python 环境。先看本地修改，用 [validate_workflow.py](scripts/validate_workflow.py) 无参数检查全部模板和 README 索引。保存已有诊断，最后逐项比较。

```bash
PLUGIN=$(pwd -P)
S="$PLUGIN/.agents/skills/diffsynth-comfyui-update/scripts"
WORK=$(mktemp -d)
git status --short
git rev-parse HEAD
python "$S/validate_workflow.py" > "$WORK/before.txt" || cat "$WORK/before.txt"
```

### 1.2 获取目标 Studio 提交

先查用户指定目录、现有 checkout 和当前环境中的 diffsynth 安装位置。本地源码已是目标版本时直接核实提交和导入路径。否则按情况选择下列一个分支。保持插件工作目录不变，使用绝对路径和 `git -C`。用户固定了 tag、分支或 SHA 时，以该引用为准，不自动切到最新版本。

**没有本地源码**时，克隆官方仓库到插件目录之外。已有同名目录时先确认内容，避免覆盖。

```bash
STUDIO="$WORK/DiffSynth-Studio"
git clone https://github.com/modelscope/DiffSynth-Studio.git "$STUDIO"
git -C "$STUDIO" rev-parse HEAD
```

**已有 checkout** 时，把下方路径替换成真实位置。先记录同步前的提交。检查远端 URL，fork 的 origin 可能是个人仓库。选择指向 modelscope/DiffSynth-Studio 的 upstream 或 origin。没有对应远端时可直接用官方 URL 拉取，无需改写用户的远端配置。

```bash
STUDIO=/absolute/path/to/DiffSynth-Studio
git -C "$STUDIO" status --short --branch
git -C "$STUDIO" remote -v
BEFORE=$(git -C "$STUDIO" rev-parse HEAD)
REMOTE=upstream
git -C "$STUDIO" fetch "$REMOTE" HEAD && TARGET=$(git -C "$STUDIO" rev-parse FETCH_HEAD)
```

- 仅在 fetch 成功后使用 TARGET。指定版本时改为拉取所需引用并核对 SHA，拉取失败不得沿用旧的 FETCH_HEAD。
- 只有当前分支是要同步的默认分支、工作区干净且 `git -C "$STUDIO" merge-base --is-ancestor "$BEFORE" "$TARGET"` 成功时，才执行 `git -C "$STUDIO" merge --ff-only "$TARGET"`。
- 有未提交改动、处于开发分支、历史分叉或需检出指定版本时，保留原 checkout。在拉取到目标引用后执行下列命令。不要 reset、强制切分支或自动 stash。用户要求使用本地未提交源码时直接读取原目录并注明差异。

```bash
git -C "$STUDIO" worktree add --detach "$WORK/studio-target" "$TARGET"
STUDIO="$WORK/studio-target"
```

拉取失败时检查远端和网络，可用本地版本继续独立分析，明确报告未核实上游最新状态。最后记录实际分析的提交，并核对运行环境。若 Python 指向另一份源码，使用目标环境或为本次命令设置 PYTHONPATH，避免把旧签名写进新模板。

```bash
git -C "$STUDIO" log -1 --format='%H %s'
PYTHONPATH="$STUDIO${PYTHONPATH:+:$PYTHONPATH}" python -c 'import diffsynth; print(diffsynth.__file__)'
```

### 1.3 找出新增与变更项

用户指定了对比范围时使用该范围。否则优先取上次已接入的 Studio 提交，或本次快进前的已知基线。确认 BASE 是目标提交的祖先。首次克隆、没有可靠基线、基线与 HEAD 相同或分支分叉时，直接比对源码、注册表、工作流和 README。不要仅凭最后一次提交或空 diff 判断没有新模型。

```bash
# 仅在已确定 BASE 时运行，例如 BASE="$BEFORE"
git -C "$STUDIO" diff --name-status -M "$BASE" HEAD -- diffsynth/pipelines examples
git -C "$STUDIO" log --oneline "$BASE"..HEAD -- diffsynth/pipelines examples
```

同时检查新增及修改的推理脚本、重命名、已有 Pipeline 的签名变化。模型配置或权重变化也可能只出现在 examples。不要因上游文件消失就删除已发布节点或模板。

## 2. 从推理示例确定接入范围

### 2.1 双向定位脚本与 Pipeline

1. 在 `examples/<架构目录>/model_inference/` 找推理脚本。若已知类名或模块名，反查哪些脚本导入它。若只知道模型名，再搜索 model_id、示例 README 和文件名。
2. 打开脚本，沿 import、别名、辅助函数和实际 `from_pretrained()` 调用定位 `diffsynth/pipelines/<模块名>.py` 中的类。确认继承和重导出。目录名与模块名不一定相同。
3. 反查插件的 `comfyui_nodes/pipeline_registry.py` 和 `pipeline_adapters.py`。用类名、模型 ID、任务和权重路径搜索 `example_workflows/` 与 README，判断是否已覆盖，不能仅比对文件名。

```bash
# 示例：同一目录包含 Avatar 和 Editing，分别追踪实际导入
ARCH=vidu_s3
EXAMPLES="$STUDIO/examples/$ARCH/model_inference"
find "$EXAMPLES" -type f -name '*.py' | sort
git -C "$STUDIO" grep -n -E 'ViduS3|vidu_s3_editing' -- 'examples/*/model_inference/*.py'
git -C "$STUDIO" grep -in 'entropack' -- "examples/$ARCH/model_inference"
git grep -in -E 'ViduS3|Vidu-S3|vidu_s3' -- comfyui_nodes example_workflows README.md
```

例如 `examples/vidu_s3/model_inference/Vidu-S3-Mini-Editing.py` 导入 `diffsynth.pipelines.vidu_s3_editing.ViduS3EditingPipeline`。同目录的 Avatar 走另一条注册路径。不要按目录名机械生成类名。

### 2.2 选择主要脚本

按**模型、任务、权重变体**分组，先列候选再决定创建或更新哪些模板。

1. 优先用户指定脚本。其余以官方模型说明、示例 README、权重来源和脚本实际调用为依据，选择官方主模型的标准推理路径。生成、编辑、数字人等不同输入输出任务分别判断。不要只按文件排序或名称中的 Base 选取。
2. 对每个入选任务查找配套 **EntroPack** 示例。文件名和正文均做大小写不敏感搜索，确认确实加载对应包。存在时通常同时提供标准版和 EntroPack 版。没有示例时不要推测包名或拼造权重地址。
3. Turbo、Distilled、Lightning、Pruned、其他量化版本或多阶段脚本，按是否为官方主推、是否改变必需参数或拓扑、是否已覆盖来取舍。仅替换提示词、种子或显存档位的重复示例通常共用一个模板。若脚本包含多套显存方案，选一套完整配置并说明选择依据。
4. 形成简短的接入清单。每行记录 Studio 脚本路径、类及模块、任务与变体、现有注册项、目标 JSON、处理动作和理由。动作可为新增注册并建图、复用注册建图、更新已有模板、已覆盖。对未选的重要变体说明原因。

例如 `Z-Image-Turbo.py` 和 `Z-Image-Turbo-EntroPack.py` 使用同一个 ZImagePipeline。先核对 `general_z_image_turbo.json` 和 `general_z_image_turbo_entropack.json`，不要重复注册或再建同义模板。

### 2.3 从每个入选脚本提取配置

按执行顺序读完选定分支，包括变量、辅助函数和保存代码。把每次加载、推理和保存操作对应到一条数据流。例如脚本用同一 pipe 先生成再编辑，通常需要一个 Loader 和两个 Inference。若第二阶段由一次调用内部的开关控制，只需一个 Inference。

| 查看位置 | 要提取的内容 |
|---|---|
| import、初始化与前处理 | 实际类、特殊依赖、图片批次、音频形状与采样率、视频 FPS、时间轴及必需素材 |
| from_pretrained | 按顺序记录每个组件的 model_id、origin_file_pattern、精度、显存策略、量化和独立配置。区分模型列表、tokenizer、processor、额外标量 |
| 加载后的调用 | LoRA 模块与强度、阶段切换、额外模型、预量化包的注册方式 |
| pipe(...) 与 __call__ | 显式参数、有效默认值、种子、步数、CFG、尺寸、时长、帧数及必须复现的变体设置 |
| 返回值及保存函数 | 图片、帧序列、音频或音视频，输出槽顺序、帧率、采样率、音画对齐方式 |

标准版和 EntroPack 版逐项比较。不能混用两个显存档位的模型、精度或量化参数。对插件无法直接表达的行为标出适配需求，再进入注册和建图。

## 3. 确认插件能加载模型并执行推理

### 3.1 对照 Studio 类和插件接口

用 [analyze_pipeline.py](scripts/analyze_pipeline.py) 检查源文件中的方法。以下命令以 Z-Image 为例。多类文件明确指定类名。静态分析仅显示本类直接定义的方法，继承、适配器和条件导入要继续追踪。

```bash
python "$S/analyze_pipeline.py" "$STUDIO/diffsynth/pipelines/z_image.py" --class-name ZImagePipeline
```

从输入到输出依次核对三处代码。下列路径均相对 `comfyui_nodes/`。

1. **加载**。对照 `pipeline_registry.py` 的 `get_from_pretrained_extra_params()` 和 `nodes/pipeline_loader.py`。Loader 总会传 torch_dtype、device、model_configs、vram_limit，跳过 parallel_config。额外 `*_config` 或 ModelConfig 注解映射模型端口，bool 映射 BOOLEAN，int/float 映射 FLOAT，其余映射 STRING。确认实际参数能接受这些值。
2. **调用**。核对 `signature_parser.py` 和 `nodes/pipeline_inference.py` 的 `build_call_kwargs()`。逐个确认示例参数是控件、连接输入、插件内部处理的参数，还是尚未支持的行为。若示例依赖当前被过滤的参数，先解决传参问题。
3. **返回**。对照 `data_conversion.py` 和 `_OUTPUT_SPECS`，从实际返回对象及保存代码确定 image、audio、video 或 audio_video。音频先查返回字典和模型属性，确有需要时给 PipelineMeta 设置 `audio_sample_rate` 回退值。

### 3.2 复用或注册一对节点

在 `comfyui_nodes/pipeline_registry.py` 中按类路径、适配器和 type_name 查找。

- **已有可用注册项**。沿用原 type_name，直接进入第 3.3 节。权重、量化方式或任务参数变化通常只需新工作流。
- **新类能直接调用**。在构造 `PIPELINE_REGISTRY` 的列表中追加唯一的 `PipelineMeta`。以下为已存在的字段示例，依次是类型名、显示名、导入路径、输出类型。重复键会覆盖旧项。
- **接口不兼容**。先参考 `comfyui_nodes/pipeline_adapters.py` 适配参数或媒体转换，再将注册路径指向 `f"{__package__}.pipeline_adapters.XxxComfyPipeline"`。核实实际返回对象的调用签名、参数转发和可选依赖，避免影响其他适配器的导入。

```python
PipelineMeta("ZImage", "Z-Image", "diffsynth.pipelines.z_image.ZImagePipeline", "image"),
```

核对 requirements.txt 与 pyproject.toml，仅在依赖下限确需变化时同步调整。发布工作流监听 main 上的 pyproject.toml。

### 3.3 获取建图使用的节点定义

注册后在新 Python 进程中运行检查，或重启目标 ComfyUI 后导出 `/object_info`。下列命令二选一。确保导出文件包含本次版本的节点。

```bash
TYPE=ZImage
PYTHONPATH="$STUDIO${PYTHONPATH:+:$PYTHONPATH}" python "$S/analyze_pipeline.py" --type-name "$TYPE" --runtime
# 已有目标服务的节点定义时可改用
python "$S/analyze_pipeline.py" --type-name "$TYPE" --object-info "$WORK/object_info.json"
```

确认 `DiffSynth<Type>Loader` 和 `DiffSynth<Type>Inference` 都出现在类映射及显示名映射中。插件会分别捕获异常，缺节点时查 `comfyui_nodes/__init__.py` 的 Skipping 日志。记录两者的真实输入名称、类型、默认值及顺序，再从节点的 RETURN_TYPES、RETURN_NAMES 或服务导出确认输出槽。缺少运行环境和可信导出时可继续静态设计，明确标记未确认的接口。

## 4. 按数据流创建工作流

### 4.1 选定模板，画出主链和分支

先确定输出文件和任务。按同类命名使用 `example_workflows/general_<模型>_<任务或变体>.json`，EntroPack 版通常加 `_entropack`，精选版沿用 `featured_`。已有等价模板就修改原文件。新建时选 **输入媒体、输出类型和加载方式**最接近的模板，检查其节点与连线，避免照搬无关模型、旧端口或外部文件路径。

从第 2.3 节的脚本记录列出以下节点。图中省略插件节点的 DiffSynth 前缀，JSON 使用实际注册名。方括号表示按任务添加的分支。

```text
MarkdownNote “Getting Started”                         独立放在画布顶部

VRAMConfig ──────────┐
[QuantizationConfig] ┴→ ModelConfig × N → MergeModelConfigs ─→ Loader.model_configs
[独立 ModelConfig] ───────────────────────────────────────────→ Loader.tokenizer_config 等
[VRAMLimit] ─────────────────────────────────────────────────→ Loader.vram_limit

Loader.pipe → [LoRAClear → LoRALoad × K] → Inference.pipe
                             ↑
                  [LoRA 的 ModelConfig]
[图片 / 视频 / 音频来源] ───────────────────→ Inference 的媒体端口
Inference ┬─ 图片 ───→ SaveImage
          ├─ 音频 ───→ SaveAudio
          └─ 视频帧及可选音轨 → CreateVideo → SaveVideo
```

| 画布区域 | 基础节点 | 由示例决定的扩展 |
|---|---|---|
| 分组上方 | 一个 Getting Started | 多参考图、时间轴等说明写在提示内 |
| VRAM/Quantization Config | VRAMConfig | VRAMLimit、其他精度策略、QuantizationConfig、MixedQuantizeConfig |
| Model Config | 每个列表组件一个 ModelConfig，每个模型列表一个 MergeModelConfigs | tokenizer、processor、LoRA 等各自的 ModelConfig |
| Loader | 每次独立加载对应一个 Loader | LoRA 链、LoadImage、LoadVideo、GetVideoComponents、LoadAudio |
| Inference | 每个需要重现的推理调用对应一个 Inference，最终结果接保存节点 | 多次调用间的尺寸、批次转换及视频封装 |

**贯穿示例**。[Z-Image Turbo 标准版](../../../example_workflows/general_z_image_turbo.json) 有 11 个节点、11 条连线。节点分别为提示框、VRAMConfig、VRAMLimit、三个主模型配置、一个 tokenizer 配置、一个 Merge、一个 Loader、一个 Inference 和一个 SaveImage。[EntroPack 版](../../../example_workflows/general_z_image_turbo_entropack.json) 保留同样的连接关系，主要替换 DiT、文本编码器的配置和输出路径。这些数量只适用于本例。

### 4.2 建立 JSON 骨架或生成草稿

将目标文件名去掉 .json 记为 NAME，草稿路径为 `DRAFT="$WORK/$NAME.json"`。按任务选择一种起点。

- **修改现有模板**。从当前工作区复制同名文件到 DRAFT，保留未提交更改。只调整目标节点和受影响的边。
- **复用相近模板**。在 DRAFT 中保留相同分支，清除不适用的节点和边。切换 Pipeline 时按新节点定义重建端口和控件，禁止只替换 type。
- **新建基础图**。用 [analyze_pipeline.py](scripts/analyze_pipeline.py) 调用 [workflow.py](scripts/workflow.py) 的 `generate_workflow()`。它会创建主链、提示和分组，后续各步检查并补齐已有节点，避免重复创建。

#### 先确定 Inference 的 widgets_values

`widgets_values` 按位置赋值。Studio 的 `__call__` 增删或重排参数后，旧值可能落到别的控件。**只写到最后一个必须保留的控件，之前的空位用前端默认值补齐，之后的默认项全部省略。** 这样能减少依赖的控件位置，仍需检查已保存的前缀是否发生变化。

1. **取得顺序和默认值**。在目标 ComfyUI 新建同类型 Inference，保持控件未改动，保存画布工作流。按节点 ID 找到导出的 `widgets_values`，逐项对照前端控件名及第 3.3 节的节点定义。以实际序列化结果为准。例如 Studio 的 height 默认 None，前端可能是 1024。
2. **确认哪些控件占位**。`PRIMARY_INPUT_NAMES` 依次为 prompt、lyrics、seed、num_inference_steps、height、width，仅保留实际存在的项。seed 后的 `control_after_generate` 单独占一位。其余按解析顺序，排除 `_EXCLUDED`、纯端口和 forceInput。转为连线的控件可能仍占位，按导出核实。
3. **确定覆盖和锁定项**。覆盖指示例值与前端默认值不同，例如将 50 步改成 8 步。锁定指即使现在等于默认值，模型变体或复现要求也必须保留该值，例如某个 Turbo 版本必须使用 8 步。没有明确要求的普通默认值不锁定。

假设某节点只有以下八个控件。此处的键顺序和数值仅用于演示，实际生成时从目标节点取得。

```json
{"prompt":"","seed":0,"control_after_generate":"randomize","num_inference_steps":50,"height":1024,"width":1024,"negative_prompt":"","cfg_scale":1.0}
```

| 要求 | 最短的 widgets_values |
|---|---|
| 全部跟随前端默认值 | `[]` |
| 仅保留提示词 | `["示例提示"]` |
| 固定种子 42 | `["", 42, "fixed"]` |
| 固定种子 42，锁定 8 步 | `["", 42, "fixed", 8]` |
| 固定种子 42，指定 512×512 | `["", 42, "fixed", 50, 512, 512]` |
| 固定种子 42，指定 CFG 为 4 | `["", 42, "fixed", 50, 1024, 1024, "", 4]` |

例如设置 512×512 时，必须保留第 4 位的 50。若直接写 `["", 42, "fixed", 512, 512]`，第一个 512 会被读作步数，宽度仍会使用默认值。

#### 将选定值传给生成器

[workflow.py](scripts/workflow.py) 的 `inference_prefix()` 将每个显式传入的控件视为必须保留。以下两个 JSON 对象仅作命令行输入，最终工作流只保存原生位置数组。

- `--widget-values` 只写需要覆盖或锁定的项。已通过 `--prompt`、`--lyrics`、`--seed` 指定的值无需重复。传入 `--seed` 时，若存在种子策略控件，生成器自动填入 `"fixed"`。同名项以 `--widget-values` 为准。
- `--widget-defaults` 用来补前面的空位。只要最后一个指定项之前有未赋值控件，就要传入**全部控件**的默认值对象，键的顺序必须与生成器识别的控件顺序一致，不能只传缺项。若顺序与前端不符，先核对版本和控件转换，再生成。

**前面没有空位**。下方 Z-Image Turbo 示例显式提供空提示词、种子 42 和 8 步，种子策略由生成器补齐，因此无需传默认值。草稿应得到 `["", 42, "fixed", 8]`。输出文件必须不存在，交付时按目标脚本填写提示词。

```bash
NAME=general_z_image_turbo
MODEL=Tongyi-MAI/Z-Image-Turbo
DRAFT="$WORK/$NAME.json"
PYTHONPATH="$STUDIO${PYTHONPATH:+:$PYTHONPATH}" python "$S/analyze_pipeline.py" \
  --type-name ZImage --generate-workflow "$DRAFT" \
  --model-configs "$MODEL|transformer/*.safetensors" "$MODEL|text_encoder/*.safetensors" \
                  "$MODEL|vae/diffusion_pytorch_model.safetensors" \
  --extra-configs "tokenizer_config|$MODEL|tokenizer/" \
  --prompt '' --seed 42 --widget-values '{"num_inference_steps":8}'
```

- 离线生成时附加 `--object-info "$WORK/object_info.json"`。模型模式必须加引号，保留通配符和目录末尾的斜杠。
- 使用 `--instructions` 传入含 Run 的第三步和补充说明。视频必须给出 `--fps`。只有对应控件存在时才传 `--prompt`、`--lyrics`、`--seed`。不需要锁定的参数省略。

**前面有空位**。对上面的八控件示意节点，若要固定种子并指定 512×512，将下列参数接到该节点的生成命令中。步数没有显式指定，生成器从完整默认值对象取出 50，得到 `["", 42, "fixed", 50, 512, 512]`。后面的 negative_prompt 和 cfg_scale 不写入数组。

```bash
--seed 42 \
  --widget-values '{"height":512,"width":512}' \
  --widget-defaults '{"prompt":"","seed":0,"control_after_generate":"randomize","num_inference_steps":50,"height":1024,"width":1024,"negative_prompt":"","cfg_scale":1.0}'
```

#### 核对草稿结构

检查草稿的顶层字段。使用可在画布打开的 ComfyUI workflow JSON。仓库采用 0.4 格式，API prompt 仅用于执行验证。

```json
{
  "last_node_id": 0, "last_link_id": 0,
  "nodes": [], "links": [], "groups": [],
  "config": {}, "extra": {}, "version": 0.4
}
```

从现在起，每添加一个节点或一条连线就同步维护下列字段。

- **节点**。分配唯一 id，type 填注册名。沿用前端的 pos、size、flags、order、mode、properties、inputs、outputs、widgets_values。以端口名称和类型定位，再读取 JSON 数组中的零基槽位。控件位置与连接槽位分别计数。
- **连线**。全局 links 追加 `[link_id, src_id, src_slot, dst_id, dst_slot, "TYPE"]`。同时把 ID 加到源 `outputs[src_slot].links` 并写入目标 `inputs[dst_slot].link`。例如标准版的 `[11, 9, 0, 10, 0, "DIFFSYNTH_PIPE"]` 把 Loader 的 pipe 接到 Inference。新图按本图 ID 和端口重新计算。
- **改线**。一个输出可分到多个目标，每条边使用独立 ID。替换输入时先清除旧边的三处引用。未连接的输入保留 `link: null`。删除节点时清理其所有边。ID 可不连续，`last_node_id` 和 `last_link_id` 至少覆盖各自最大值。

### 4.3 先放置 Getting Started，预留画布空间

按[布局与提示框示例](references/layout.md)安排四个功能区。先根据任务写第三步，完成连线后再用真实节点标题复核。

每份 workflow 恰好一个标题为 **Getting Started** 的 `MarkdownNote`。已有则更新，缺少则创建。允许其他用途的说明节点。它使用唯一 ID，放在 nodes 首位、四个功能分组上方，inputs 和 outputs 均为空，widgets_values 仅含一个英文 Markdown 字符串。参考 `example_workflows/general_qwen_image.json`。

```text
## This workflow requires the **DiffSynth-ComfyUI** custom node pack.

 1. Open ComfyUI Manager, search for **DiffSynth-ComfyUI**, and click **Install** or **Update**.
 2. Restart ComfyUI and reopen this workflow.
 3. Enter a prompt in the **<Display Name> Inference** node and click **Run**.

### [Installation guide](https://github.com/modelscope/DiffSynth-ComfyUI#installation) · [Quick start](https://github.com/modelscope/DiffSynth-ComfyUI#quick-start)
```

- 替换第三步中的占位符。按实际节点标题说明输入和点击 Run 前的操作。图像编辑说明选图和编辑指令，音乐说明歌词与描述，多阶段说明用户需要修改哪个节点。没有 prompt 时不要要求用户输入 prompt。
- 需要上传视频、音频或多张参考图时，写清必需与可选输入、批处理连线、帧率或时间区间。可在第三步和链接之间增加小节。参考 `general_vidu_s3_mini_avatar_entropack.json`、`general_magi2_preview.json`。禁止虚构端口、文件或数量限制。
- pos 为 [20, 0]，size 默认 [600, 170]，color 为 #354d69，bgcolor 为 #1d2a3a。长说明参考 [700, 285]、[800, 305]，按实际换行调整，确保文字完整可见且不遮挡分组。功能节点、分组和紧凑格式见 [布局参考](references/layout.md)。

### 4.4 先配置显存和量化，再创建模型组件

1. **分配显存策略**。对照脚本逐个标记组件的 offload、onload、preparing、computation 设备和精度。相同策略共享一个 `DiffSynthVRAMConfig`，八个控件按上述阶段的 device、dtype 交替排列。需要 float32 的音频组件等单独处理。生成器默认给合并列表的所有组件接同一策略，核对后拆分或断开不适用的连接。
2. **核对显存上限**。`DiffSynthVRAMLimit` 输出接 Loader.vram_limit。常用 `["cuda", 0.5]` 的 0.5 是从显存总量扣除的 GiB 数。不能把示例的 24 GiB 总预算直接填到 buffer_size。无需限制时检查 Loader 的默认行为，去掉无用途的节点。
3. **选择量化方式**。若示例显式构造 QuantizeConfig，按 `comfyui_nodes/nodes/quant_config.py` 设置 method、mode、target_modules、exclude_modules、load_prequantized。多策略时将 1–4 路接入 MixedQuantizeConfig，由外层控制预量化加载。仅把输出连到目标组件的 quant_config。
4. **建立模型列表**。按 `model_configs` 的原顺序创建 `DiffSynthModelConfig`。普通远程组件填 `[model_id, origin_file_pattern]`，分片通配符作为一个模式保留。需要其他值时按顺序补 path、download_source、register_sidecar。发布模板避免本机绝对路径。按前面记录连接各自的 vram_config 和 quant_config。
5. **处理 EntroPack**。沿脚本辅助函数检查包的加载方式。若脚本下载同名 JSON 并追加到 MODEL_CONFIGS，给对应 .safetensors 包开启 register_sidecar。若已支持直接加载则按示例直连。文件名含 EntroPack 不足以判定需要 sidecar 或额外量化节点。
6. **分流**。主模型按原顺序接 MergeModelConfigs.model_config_1 至 model_config_8，第一项必接。超过八项时检查插件适配方案，不能丢组件或把列表当成单个配置。对 tokenizer、processor、阶段配置和 LoRA 另建 ModelConfig，分别保留给对应端口。

以 Z-Image Turbo 为例，按 transformer、text_encoder、VAE 顺序接入 Merge，tokenizer 独立。EntroPack 版前两项的控件如下，VAE 和 tokenizer 仍指向原模型。

```json
[
  ["DiffSynth-Studio/EntroPackPreQuants", "models/Z-Image-Turbo/dit_4bpp.safetensors", "", "modelscope", true],
  ["DiffSynth-Studio/EntroPackPreQuants", "models/Z-Image-Turbo/text_encoder_4bpp.safetensors", "", "modelscope", true]
]
```

### 4.5 加载 Pipeline，接好 pipe 路径

1. 创建 `DiffSynth<Type>Loader`。Merge 输出接 model_configs，独立配置按名称接 tokenizer_config、processor_config 等。核对 vram_limit 及各端口的实际槽位，尤其是 Loader 带额外标量控件时。
2. Loader 的控件以 torch_dtype、device 开头，生成器预填 `["bfloat16", "cuda"]`。按实际环境和示例调整，并核对后续布尔、数值、字符串控件。模型列表和独立配置通过连线传递。
3. 创建配套的 `DiffSynth<Type>Inference`，通常将 Loader.pipe 直接接 Inference.pipe。示例外部加载 LoRA 时，按需要先清理已有 LoRA，再按顺序串接 LoRALoad。每个 lora_config 接独立 ModelConfig，确认 module、alpha。若脚本通过 Loader 的阶段专用参数加载 LoRA，不要再次挂载。
4. 同一 pipe 多次调用时，分别连接每个 Inference 的 pipe。LoRA 节点会修改同一对象，不能假定分叉后各支路状态彼此独立。需要不同权重或独立状态时按实际加载流程区分来源。

### 4.6 接入素材和阶段之间的数据

按第 2.3 节为每个调用列出必需输入。端口在 UI 中标为 optional 或 `*` 时，也要满足该任务的实际要求。以 `data_conversion.py` 和适配器为准，确认图像批次、音频字典和 references 的结构。

| 任务 | 连接与检查 |
|---|---|
| 纯文生图、文生视频 | 通过实际 prompt 控件输入文本，未使用的编辑端口留空 |
| 图像编辑、多参考图 | LoadImage 的 IMAGE 接目标图像端口。需要批次时按脚本顺序合批，首帧、编辑图和参考图保持各自语义 |
| 视频编辑 | [Vidu 编辑示例](../../../example_workflows/general_vidu_s3_mini_editing.json) 中 LoadVideo → GetVideoComponents。帧接 video，源帧率接 source_fps，独立 LoadImage 接 reference_images |
| 音频驱动 | LoadAudio 的 AUDIO 接驱动音频端口，首帧另接。对齐 prompts、time_ranges、duration 与音频长度，核实采样率和声道 |
| 先生成再编辑 | [Ideogram 示例](../../../example_workflows/general_ideogram4_6_dev.json) 中首个结果接第二个 Inference.edit_image，GetImageSize 提供 width、height。检查两个节点的 pipe 和控件各自对应哪次调用 |

### 4.7 连线后逐个核对 Inference，裁剪已有数组

1. 对每次调用按第 4.2 节核对最终控件顺序。字符串列表按换行、数字序列按逗号、时间区间按示例 JSON 编码。Literal 默认 None 使用 `literal_none_option()` 的实际标签，执行时省略该参数。
2. 已有模板先按历史签名还原参数意图。遇到增删、重排、改名或端口转换时，先按名称迁移。无法确认时保留该节点并报告歧义，继续检查其他节点。
3. 保留用户提示词、歌词、种子和生成后策略。逐项确认变体依赖的步数、CFG、尺寸、帧数、时长和两阶段开关。例如 LTX-2 的两阶段模板需要保留到 `use_two_stage_pipeline`，包括前面所有占位。
4. 从数组末尾向前，仅删除类型和值均与前端默认值一致且未锁定的连续项。遇到锁定项、非默认值或未知值立即停止。区分 false 和 0、空串和空格、字符串和数组。不要跳删中间项、重排已发布控件或引入命名数组和迁移元数据。

用 [validate_workflow.py](scripts/validate_workflow.py) 获取只读裁剪建议。运行 `python "$S/validate_workflow.py" path/to/workflow.json --layouts /tmp/layouts.json`。按每个 Inference 的 ID 提供完整有序 defaults 和 lock。下例仅为三个控件的示意，不能直接套用。脚本不推断历史顺序、锁定意图或前端默认值。

```json
{"10":{"defaults":{"prompt":"","seed":0,"control_after_generate":"randomize"},"lock":["seed","control_after_generate"]}}
```

### 4.8 连接最终输出并整理画布

| 注册的 output_type | 从 Inference 输出到保存节点 |
|---|---|
| image | 槽 0 IMAGE → SaveImage.images |
| audio | 槽 0 AUDIO → SaveAudio.audio |
| video | 槽 0 IMAGE → CreateVideo.images，CreateVideo.video → SaveVideo.video |
| audio_video | 槽 0 IMAGE → CreateVideo.images，槽 1 AUDIO → CreateVideo.audio，再接 SaveVideo。需要单独音轨时另接 SaveAudio |

- 核对输出 FPS、帧数、时长和音频同步。输入视频的源 FPS 与 CreateVideo 的成片 FPS 分开处理。中间结果只有需要保留时才接保存节点。
- 输出前缀统一为 `DiffSynth/<文件名去掉 .json>`，保留 general_ 或 featured_。从保存节点反向追踪，确认能到达正确的 Inference、媒体输入、Loader 和所有模型组件。
- 按[布局规范](references/layout.md)排四个功能区，重新计算组框。检查提示中的节点名称、素材和 Run 操作与最终图一致。新图可用 [workflow.py](scripts/workflow.py) 的 `compact()` 输出紧凑 JSON，已有模板避免全文件重排。

## 5. 验收并更新工作流索引

### 5.1 检查草稿及前端行为

1. 用 [validate_workflow.py](scripts/validate_workflow.py) 检查每个草稿，执行 `python "$S/validate_workflow.py" "$DRAFT"`。若直接局部修改已有模板，传实际文件路径。修复新增的计数器、连线、提示、分组及保存路径问题。
2. 在目标前端导入草稿或用 `loadGraphData` 加载，检查节点缺失、控件顺序、端口、提示可读性和遮挡。用 `graphToPrompt()` 对照脚本检查按名称导出的参数及每条输入的来源和输出槽。种子策略另查前端。精简时比较前后两次导出，确认有效参数不变且再次裁剪结果一致。
3. 模型、素材和算力可用时分别执行标准版和 EntroPack 版。确认加载、推理、保存成功，检查输出种类、尺寸、帧率和音画同步。无法执行的检查注明原因，继续其余独立验证。

### 5.2 保存模板，复查仓库

将验收后的新文件放入 `example_workflows/`。同名文件先比较再局部合并。更新 README 的 Workflow Index，按图片、视频及音视频、音频选择表格，模型已有条目时在原行追加相对链接。例如在 README 中使用相对路径 `example_workflows/general_z_image_turbo_entropack.json`，链接文字为 Turbo EntroPack。检查最终文件与验收版本一致。

```bash
# 每个目标文件分别检查，再无参数检查全仓与 README 索引
python "$S/validate_workflow.py" "example_workflows/$NAME.json"
python "$S/validate_workflow.py" > "$WORK/after.txt" || cat "$WORK/after.txt"
diff -u "$WORK/before.txt" "$WORK/after.txt"
git diff --check
git status --short
```

查看未跟踪文件，区分存量问题与新增问题。若本次改动涉及 Skill 辅助脚本，执行 [test_workflow.py](scripts/test_workflow.py) 的离线回归测试 `python "$S/test_workflow.py"`。它覆盖四种输出、提示、连线和控件裁剪，实际模型仍需按第 5.1 节验证。

交付时列出 Studio 提交、入选脚本与工作流的对应关系、注册或复用结果、索引变更和验证范围。精简已有模板时按文件和节点 ID 说明长度变化、最后保留项及原因。单列预期迁移差异和未验证的行为。
