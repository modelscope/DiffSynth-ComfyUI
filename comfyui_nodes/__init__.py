from .nodes import (VRAMConfigNode, QuantizationConfigNode, MixedQuantizeConfigNode,
                    ModelConfigNode, VRAMLimitNode, MergeModelConfigsNode, generate_loader_nodes,
                    LoRAClearNode, LoRALoadNode, generate_inference_nodes,
                    StageGateNode, STAGE_IMPORT_ERROR)
from .pipeline_registry import PIPELINE_REGISTRY

NODE_CLASS_MAPPINGS = {
    "DiffSynthVRAMConfig": VRAMConfigNode,
    "DiffSynthQuantizationConfig": QuantizationConfigNode,
    "DiffSynthMixedQuantizeConfig": MixedQuantizeConfigNode,
    "DiffSynthModelConfig": ModelConfigNode,
    "DiffSynthVRAMLimit": VRAMLimitNode,
    "DiffSynthMergeModelConfigs": MergeModelConfigsNode,
    "DiffSynthLoRAClear": LoRAClearNode,
    "DiffSynthLoRALoad": LoRALoadNode,
}
if STAGE_IMPORT_ERROR is None:
    NODE_CLASS_MAPPINGS["DiffSynthStageGate"] = StageGateNode

try:
    NODE_CLASS_MAPPINGS.update(generate_loader_nodes())
    NODE_CLASS_MAPPINGS.update(generate_inference_nodes())
except Exception as e:
    print(f"[DiffSynth-ComfyUI] Pipeline node registration failed: {e}")

NODE_DISPLAY_NAME_MAPPINGS = {
    "DiffSynthVRAMConfig": "DiffSynth: VRAM Config",
    "DiffSynthQuantizationConfig": "DiffSynth: Quantization Config",
    "DiffSynthMixedQuantizeConfig": "DiffSynth: Mixed Quantize Config",
    "DiffSynthModelConfig": "DiffSynth: ModelConfig",
    "DiffSynthVRAMLimit": "DiffSynth: VRAM Limit",
    "DiffSynthMergeModelConfigs": "DiffSynth: Merge ModelConfigs",
    "DiffSynthLoRAClear": "DiffSynth: LoRA Clear",
    "DiffSynthLoRALoad": "DiffSynth: LoRA Load",
    "DiffSynthStageGate": "DiffSynth: Stage Gate (Breakpoint)",
}
for type_name, meta in PIPELINE_REGISTRY.items():
    NODE_DISPLAY_NAME_MAPPINGS[f"DiffSynth{type_name}Loader"] = f"DiffSynth: {meta.display_name} Loader"
for type_name, meta in PIPELINE_REGISTRY.items():
    NODE_DISPLAY_NAME_MAPPINGS[f"DiffSynth{type_name}Inference"] = f"DiffSynth: {meta.display_name} Inference"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
