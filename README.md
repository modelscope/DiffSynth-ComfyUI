# DiffSynth-ComfyUI

A ComfyUI custom node plugin for the open-source framework [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio). It integrates DiffSynth-Studio's model configuration, quantization, LoRA, and inference pipeline capabilities into [ComfyUI](https://github.com/comfyanonymous/ComfyUI), enabling node-based image, video, and audio generation and editing.

<p align="center">
  <img src="https://github.com/user-attachments/assets/be990357-5b44-4f3b-b646-a80f2f7567d5" alt="DiffSynth-ComfyUI" width="100%">
</p>

## Installation

### Option 1: ComfyUI Registry

**ComfyUI Desktop** / **ComfyUI-Manager**:

- Open the sidebar **Manage Extensions** or **Manager**
- Search for DiffSynth-ComfyUI
- Click Install, then restart ComfyUI

### Option 2: Manual git clone

1. Install ComfyUI

```bash
git clone https://github.com/comfyanonymous/ComfyUI.git
cd ComfyUI
pip install -r requirements.txt
```

2. Install DiffSynth-Studio

```bash
pip install git+https://github.com/modelscope/DiffSynth-Studio.git
```

3. Install this plugin

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/modelscope/DiffSynth-ComfyUI.git
cd ..
python main.py
```


> If you need quantization features, install the quantization extras:
> ```bash
> pip install "diffsynth[quant] @ git+https://github.com/modelscope/DiffSynth-Studio.git"
> ```

> **ComfyUI compatibility.** Every single-model node only needs ComfyUI's core modules. The
> multi-stage feature (Stage Gate and take recording) additionally uses the newer
> `comfy_api.latest` API; on an older ComfyUI it is skipped with a message in the console and
> the rest of the plugin — including all single-model loaders and inference nodes — still loads.

Once started, open the ComfyUI address shown in the terminal (typically `http://127.0.0.1:8188`) in your browser.


## Quick Start

### Using Preset Workflows

1. Open the ComfyUI interface
2. Click the **Template** tab in the left sidebar and select any DiffSynth template
3. Modify parameters such as `prompt` and `seed` in the Inference node
4. Click Run

### Building a Workflow from Scratch

Right-click on a blank canvas to add nodes, then connect them in the following order:

```
VRAMConfig → ModelConfig → MergeModelConfigs ───┐
                                                ├──→ Loader → Inference → SaveImage
                              VRAMLimit ────────┘
```

#### Example: Qwen-Image Text-to-Image

1. Add a VRAM Config node to configure VRAM strategy for each stage (optional)
2. Add 3 ModelConfig nodes with the following settings:
   - `model_id`: `Qwen/Qwen-Image`, `origin_file_pattern`: `transformer/diffusion_pytorch_model*.safetensors`
   - `model_id`: `Qwen/Qwen-Image`, `origin_file_pattern`: `text_encoder/model*.safetensors`
   - `model_id`: `Qwen/Qwen-Image`, `origin_file_pattern`: `vae/diffusion_pytorch_model.safetensors`
3. Connect the VRAM Config output to the `vram_config` input of all 3 ModelConfig nodes
4. Add a Merge ModelConfigs node and connect the outputs of the 3 ModelConfig nodes
5. Add a VRAM Limit node (optional)
6. Add a Qwen Image Loader node and connect `model_configs` and `vram_limit`
7. Add a Qwen Image Inference node and connect the `pipe` output from the Loader
8. Add a built-in SaveImage node and connect the `image` output from the Inference node
9. Fill in the `prompt` in the Inference node and click Run



### Multi-Stage Workflows with Breakpoints

Open `example_workflows/stage_ad_film_final.json`, `stage_music_mv_final.json`, or
`stage_kids_animation_final.json` for a complete project. Model configuration and loading live inside
**Models** subgraphs; prompts, generation parameters, previews and breakpoints stay on the main canvas.

Each generation part ends in a **Stage Gate**. Give it a unique `stage` name and set the Inference
node's `seed` control to **randomize**, so that every Run produces a different take. The Loader picks
the stage up from the gate on its own.

1. Run to generate the current stage. Its gate stores a take and holds everything after it.
2. Run again, or click **New take**, to collect another candidate with a different seed.
3. Click **Accept & continue** on a candidate. The gate turns green; the next Run generates the next stage.
4. Click **Reopen stage** to cancel a selection. This also deselects later stages, keeping their samples.
   The next Run starts from the reopened stage.
5. **Clear all takes** deletes this stage's samples and deselects later stages, keeping their samples.
   Choosing a different accepted candidate also deselects later stages.

With no selections, Run generates the first stage. With some selections, it generates the next open
stage. With every gate green, Run executes the final assembly. Generators and their connected loaders
stay idle outside the current stage. A waiting stage's samples can be previewed, but cannot be selected
until the earlier stages are accepted.

Takes persist under `output/diffsynth_stages/<stage>/`. A take is stored as the media file it
produced — PNG for a still, MP4 for a clip, FLAC for sound-only stages — so the folder holds nothing
else and the same file doubles as the preview. A clip recorded together with its sound keeps the
sound inside the same MP4 (re-encoded as AAC), so a video stage hands back one file rather than a
clip plus a separate track. Use distinct stage names for independent projects. A video stage
connects frames to `value` and its sound to `audio` on the same gate. Route both into final assembly
through the gate's outputs.

The Loader has no `stage` field of its own: the gates it feeds are the only source of stage names,
so naming a gate is all it takes. A loader that feeds no gate (a single-model workflow) takes part in
no stage at all. Models are released when the last stage a loader serves accepts a take. YuE2's audio VAE needs
float32; its ModelConfig uses a separate float32 VRAMConfig in `general_yue2.json` and the MV example.

HTTP operations are `GET /diffsynth_stages`, `GET /diffsynth_stages/<stage>`, and
`POST /diffsynth_stages/<stage>/{accept,reopen,clear}`. Accept takes `{"take": 2}`; all three POST
operations accept `"downstream": ["later_stage", ...]` to deselect the stages following this gate.
The frontend supplies that list from the graph's execution order, including subgraphs.

## Node Reference

All nodes are located under the `DiffSynth` category in the ComfyUI node menu, organized into 5 subcategories:

### DiffSynth/config — Model & VRAM Configuration

| Node | Function |
|------|----------|
| **VRAM Config** | Configures DiffSynth-Studio's four-level VRAM management strategy (offload / onload / preparing / computation), specifying device and data dtype for each stage. Connect the output to the `vram_config` input of ModelConfig nodes. |
| **VRAM Limit** | Limits the available VRAM during inference, reserving `buffer_size` GB for the system. Connect the output to the `vram_limit` input of the Loader. |
| **ModelConfig** | Declares a model file's download source (`model_id`) and file path (`origin_file_pattern`). |
| **Merge ModelConfigs** | Merges multiple ModelConfig nodes into a single list for the Loader's `model_configs` input. |
| **Quantization Config** | Configures the model quantization scheme. `method` selects the quantization method (supports bitsandbytes NF4/FP4, etc.), `mode` selects the quantization mode. Optionally use `target_modules` and `exclude_modules` to control the quantization scope. Connect the output to the `quant_config` input of ModelConfig. |
| **Mixed Quantize Config** | Combines multiple Quantization Configs to apply different quantization strategies to different modules. Outputs a merged quant_config after connecting multiple Quantization Config inputs. |

### DiffSynth/loader — Pipeline Loaders

Each pipeline has a corresponding Loader node that loads model weights, applies VRAM management strategy, and returns a `pipe` object.

Inputs:
- `model_configs` (required): Merged configuration from Merge ModelConfigs
- `torch_dtype`: Model precision
- `device`: Inference device
- `vram_limit` (optional): From a VRAM Limit node
- The stage names come from the gates this Loader feeds; there is no `stage` input. Models are released on the execution thread after selection
- Other optional parameters: Vary by pipeline

### DiffSynth/inference — Pipeline Inference

Each pipeline has a corresponding Inference node that receives a `pipe` object and performs inference.

Parameters fall into two categories:
- **Widgets**: Parameters such as prompt, seed, num_inference_steps, height, and width that can be edited directly on the node
- **Connection inputs**: Parameters such as input_image and edit_image that are passed in via connections

An Inference node that feeds a Stage Gate stays idle unless that gate is the one recording, so a queue
never generates a stage you are not working on.

### DiffSynth/LoRA — LoRA Management

| Node | Function |
|------|----------|
| **LoRA Clear** | Clears all loaded LoRA weights on the pipeline. Usage: connect the `pipe` output from the Loader, then chain to LoRA Load after clearing old weights |
| **LoRA Load** | Loads a LoRA weight to a specified module. `lora_config` connects to a ModelConfig (declaring the LoRA file source), `module` specifies the target module, and `alpha` controls the strength. Multiple LoRA Load nodes can be chained to stack multiple LoRAs: `Loader → LoRA Clear → LoRA Load → LoRA Load → Inference` |

### DiffSynth/stage — Breakpoints for Multi-Stage Workflows

| Node | Function |
|------|----------|
| **Stage Gate** | Breakpoint at the end of a stage. `value` takes any type (image, video frames, audio, text) and every queue stores it as a new take while this gate is the first one in execution order without an accepted take; everything downstream stays blocked until a take is accepted. Outputs are `value`, `audio` and `take_index`: an accepted gate serves the stored take, and the optional `audio` input stores the sound a video stage generated with its frames so that both are released by the same breakpoint. `preview_fps` sets the frame rate of the mp4 a multi-frame take is stored as; the next stage waits for another Run. |
