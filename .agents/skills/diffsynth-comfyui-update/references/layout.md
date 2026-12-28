# 工作流布局与排版

## Getting Started 提示文本框

每份工作流在画布左上方放一个标题为 `Getting Started` 的 `MarkdownNote`，位于 `nodes` 数组首位。它独立于下方四个功能分组，不参与连线、列内排序或分组边界计算。已有同名提示时原位更新，保留任务专用说明。

以下节点取自 [Qwen Image 示例](../../../../example_workflows/general_qwen_image.json)。复用时分配唯一 ID，按实际节点顺序设置 order，并更新 last_node_id。按 [SKILL.md](../SKILL.md) 第 4.3 节修改第三步及附加说明，保留安装、重启和文档链接。整段 Markdown 作为 `widgets_values` 的唯一字符串。

```json
{
  "id": 12,
  "type": "MarkdownNote",
  "pos": [20, 0],
  "size": [600, 170],
  "flags": {},
  "order": 11,
  "mode": 0,
  "inputs": [],
  "outputs": [],
  "title": "Getting Started",
  "properties": {},
  "widgets_values": [
    "## This workflow requires the **DiffSynth-ComfyUI** custom node pack.\n\n 1. Open ComfyUI Manager, search for **DiffSynth-ComfyUI**, and click **Install** or **Update**.\n 2. Restart ComfyUI and reopen this workflow.\n 3. Enter a prompt in the **Qwen Image Inference** node and click **Run**.\n\n### [Installation guide](https://github.com/modelscope/DiffSynth-ComfyUI#installation) · [Quick start](https://github.com/modelscope/DiffSynth-ComfyUI#quick-start)"
  ],
  "color": "#354d69",
  "bgcolor": "#1d2a3a"
}
```

### 按提示框高度定位功能区

新建模板先确定提示框高度 H，再计算**画布绝对坐标**。提示框起点为 `[20, 0]`，底边与分组顶部间隔 50 px。分组标题和内边距占 90 px，故首行功能节点的 `FIRST_Y = H + 140`。生成器从相对 y=20 整体下移 H+120，结果相同。不要对已生成的坐标重复加偏移。

| 内容 | 提示框 size | 分组顶部 y | 首行节点 y |
|---|---|---:|---:|
| 标准三步说明 | [600, 170] | 220 | 310 |
| 多参考图或音频操作 | [700, 285] | 335 | 425 |
| 较长的任务说明 | [800, 305] | 355 | 445 |

在前端确认最后一行链接完整可见。文字换行过多时加宽或增高提示框，再按实际高度检查下方空间。已有布局仅在发生遮挡时移动功能节点和分组，保持组内相对位置。

## 功能节点和分组

功能节点分成**四大功能区**，从左到右依次排列。每个功能区用一个分组背景框（group）包围，沿 x 轴相互分离。

**常量定义**：

```
VQ_V_GAP = 100   # VRAM/Quantization 区块内节点间垂直间距
MC_V_GAP = 60    # Model Config 区块内同列节点间垂直间距
LD_V_GAP = 60    # Loader 区块内同列节点间垂直间距
INF_V_GAP = 60   # Inference 区块内同列节点间垂直间距
H_SUB_GAP = 60   # 同一功能区内子列间水平间距
GROUP_BBOX_PAD = 20     # bbox 四周 padding
GROUP_BBOX_TITLE_H = 70 # bbox 顶部标题区高度
```

**功能节点标准尺寸**（`size` 字段，`{"0": width, "1": height}`）：

| 节点类型 | width | height |
|----------|-------|--------|
| VRAMConfig | 280 | 180 |
| QuantizationConfig | 300 | 170 |
| ModelConfig | 320 | 150 |
| MergeModelConfigs | 280 | 210 |
| VRAMLimit | 240 | 100 |
| LoRAClear | 200 | 80 |
| LoRALoad | 280 | 120 |
| Loader（标准） | 340 | 200 |
| Inference（标准） | 380 | 420 |
| LoadImage | 300 | 300 |
| LoadVideo | 300 | 200 |
| GetVideoComponents | 300 | 120 |
| SaveImage | 300 | 140 |
| CreateVideo | 300 | 200 |
| SaveVideo | 340 | 120 |
| SaveAudio | 300 | 120 |

### 四大功能区布局

**功能区 1：VRAM/Quantization Config**（x=20，单列）

包含：VRAMConfig、QuantizationConfig、MixedQuantizeConfig、VRAMLimit

排序规则：VRAMConfig 在最上方，其次 QuantizationConfig/MixedQuantizeConfig，VRAMLimit 在最下方。按 id 排序。

```
y = FIRST_Y（起始）
每个节点 y = 前一个节点底边 + VQ_V_GAP
```

**功能区 2：Model Config**（三子列布局）

通过追踪 link 关系自动分类每个 ModelConfig 节点：
- 输出连接到 `MergeModelConfigs` → Col1
- 输出连接到 `LoRALoad.lora_config` → Col3 下方
- 输出连接到 Loader 的 `tokenizer_config`/`processor_config` 等 → Col3 上方

| 子列 | X 坐标 | 内容 | 说明 |
|------|--------|------|------|
| Col1 | 420 | 传入 MergeModelConfigs 的 ModelConfig | 按 id 排序，从上到下堆叠 |
| Col2 | 800 | MergeModelConfigs | 按 id 排序 |
| Col3 | 1140 | 其他 ModelConfig | 上方=直连 Loader 的，下方=LoRA ModelConfig |

Col3 内部顺序：直连 Loader 的 ModelConfig 在上方（按 id 排序），LoRA ModelConfig 在下方（按 id 排序），两组之间用 `MC_V_GAP` 间隔。

**功能区 3：Loader**（1-2 子列）

| 子列 | X 坐标 | 内容 | 说明 |
|------|--------|------|------|
| Sub1 | 1560 | Loader、LoadImage、LoadVideo、GetVideoComponents | 按 id 排序 |
| Sub2 | 2000 | LoRAClear、LoRALoad（按示例需要） | 按 id 排序 |

**功能区 4：Inference**（2 子列）

Inference 的 x 坐标取决于是否有 LoRA 节点：
- 无 LoRA：`inf_x = 2000`，`save_x = 2440`
- 有 LoRA：`inf_x = 2440`，`save_x = 2880`

| 子列 | X 坐标 | 内容 | 说明 |
|------|--------|------|------|
| Col1 | inf_x | Inference 节点 | 按 id 排序 |
| Col2 | save_x | SaveImage/SaveAudio、CreateVideo、SaveVideo | Create 在前，Save 在后 |

如果存在其他 Inference 节点，放在 Inference 列下方，起始 y = Inference 和 Save 列底边的较大值 + `INF_V_GAP`。

### Y 坐标计算规则

所有子列均从 `y = FIRST_Y` 开始，同列内每个节点 y = 前一个节点底边 + 对应 V_GAP。

### 分组背景框（groups）

每个功能区生成一个 group 对象，`bounding` 由组内所有节点的实际位置精确计算：

```python
min_x = min(node.pos[0] for node in group_nodes)
min_y = min(node.pos[1] for node in group_nodes)
max_x = max(node.pos[0] + node_width for node in group_nodes)
max_y = max(node.pos[1] + node_height for node in group_nodes)
bbox = [min_x - GROUP_BBOX_PAD, min_y - GROUP_BBOX_PAD - GROUP_BBOX_TITLE_H,
        (max_x - min_x) + 2 * GROUP_BBOX_PAD,
        (max_y - min_y) + 2 * GROUP_BBOX_PAD + GROUP_BBOX_TITLE_H]
```

四个 group 的配置：

| 分组标题 | 颜色 | font_size |
|---------|------|-----------|
| VRAM/Quantization Config | `#88aACC` | 24 |
| Model Config | `#CC88AA` | 24 |
| Loader | `#aACC88` | 24 |
| Inference | `#CCAA88` | 24 |

**bbox 验证检查**：
- 提示框底边的 y 坐标不大于任一分组顶部的 y 坐标，提示框与分组无重叠
- 四个 group 的 bbox 之间零重叠（x 范围严格分离）
- 每个 group 的 bbox 完整覆盖其所有内部节点

## 布局示例

标准图片工作流，含三个合并模型、一个独立 tokenizer 和一个量化节点。下图标注画布绝对坐标，方框宽度仅作示意。

```text
(20, 0) ┌──────────────────────────────────────────┐
        │ Getting Started · MarkdownNote (600×170) │
        │ 1. Install or update DiffSynth-ComfyUI   │
        │ 2. Restart ComfyUI and reopen workflow   │
        │ 3. Enter a prompt and click Run          │
        │ Installation guide · Quick start         │
y=170   └──────────────────────────────────────────┘
                    50 px
y=220   VRAM/Quantization    Model Config                            Loader       Inference
        x=20                 x=420        x=800       x=1140         x=1560       x=2000      x=2440
y=310   VRAMConfig           ModelConfig  Merge       tokenizer      Loader       Inference   SaveImage
y=520                        ModelConfig
y=590   QuantizationConfig
y=730                        ModelConfig
y=860   VRAMLimit
```

## JSON 紧凑格式

workflow JSON 必须使用**紧凑格式**（sensenova-style），不可使用 `json.dump(indent=2)` 的默认缩进格式。紧凑格式规则：

- 简单对象/数组（所有值为标量且总长 ≤120 字符）→ 单行内联
- `pos` 字段 → 内联 `[x, y]`
- `size` 字段 → 功能节点内联 `{"0": w, "1": h}`，MarkdownNote 使用 `[w, h]`
- `flags`/`properties` 字段（值全为标量）→ 内联
- `widgets_values`（全为标量且总长 ≤120）→ 单行内联
- `links` 数组 → 每条 link 单行内联 `[id, src_id, src_slot, tgt_id, tgt_slot, "TYPE"]`
- `inputs`/`outputs` 数组 → 每个元素如果全为标量则单行内联，否则展开
- `groups` 数组 → 每个 group 如果总长 ≤200 则单行内联
- `nodes` 数组 → 每个节点展开为多行，但内部简单字段尽量内联
- 空数组 → `[]`，空对象 → `{}`
- 长字符串（>80 字符）→ 独立一行
