from .vram_config import VRAMConfigNode
from .quant_config import QuantizationConfigNode, MixedQuantizeConfigNode
from .model_config import ModelConfigNode, MergeModelConfigsNode
from .vram_limit import VRAMLimitNode
from .pipeline_loader import generate_loader_nodes
from .lora import LoRAClearNode, LoRALoadNode
from .pipeline_inference import generate_inference_nodes

try:
    from .stage import StageGateNode
    STAGE_IMPORT_ERROR = None
except ImportError as exc:
    # An older ComfyUI may lack the APIs the stage gate is built on. The gate vanishes, everything
    # else still registers, and the failure is reported by the caller instead of breaking the plugin.
    StageGateNode = None
    STAGE_IMPORT_ERROR = exc
