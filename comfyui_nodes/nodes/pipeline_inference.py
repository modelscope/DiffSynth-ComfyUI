import inspect
from typing import Literal, get_origin

from ..data_conversion import convert_parameter, convert_pipeline_output
from ..pipeline_registry import PIPELINE_REGISTRY, get_pipeline_class
from ..signature_parser import PRIMARY_INPUT_NAMES, literal_none_option, parse_call_signature
from ..type_defs import PIPE


_OUTPUT_SPECS = {
    "image": (("IMAGE",), ("image",)),
    "video": (("IMAGE",), ("video",)),
    "audio": (("AUDIO",), ("audio",)),
    "audio_video": (("IMAGE", "AUDIO"), ("video", "audio")),
}


def build_call_kwargs(pipe, kwargs):
    parameters = inspect.signature(pipe.__call__).parameters

    result = {name: kwargs[name] for name in PRIMARY_INPUT_NAMES if kwargs.get(name) is not None}
    for name, value in kwargs.items():
        if name not in parameters or value is None:
            continue
        parameter = parameters[name]
        if parameter.default is None and get_origin(parameter.annotation) is Literal:
            if value == literal_none_option(parameter.annotation):
                result.pop(name, None)
                continue
        if name not in result:
            result[name] = convert_parameter(name, value, parameter.annotation)
    return result


def _create_inference_node(type_name, meta):
    required, optional = parse_call_signature(get_pipeline_class(type_name), type_name)
    required = {"pipe": (PIPE,)} | required
    return_types, return_names = _OUTPUT_SPECS.get(meta.output_type, _OUTPUT_SPECS["audio_video"])

    def input_types(cls, _required=required, _optional=optional):
        return {"required": _required, "optional": _optional}

    def execute(self, _meta=meta, **kwargs):
        pipe = kwargs.pop("pipe")
        inputs = build_call_kwargs(pipe, kwargs)
        # Older Wan workflows serialized "Left" even for models without camera control.
        if _meta.type_name == "WanVideo" and inputs.get("camera_control_direction") == "Left":
            dit = getattr(pipe, "dit", None)
            if hasattr(dit, "control_adapter") and dit.control_adapter is None:
                del inputs["camera_control_direction"]
        result = pipe(**inputs)
        return convert_pipeline_output(result, pipe, _meta)

    return type(f"DiffSynth{type_name}Inference", (), {
        "INPUT_TYPES": classmethod(input_types),
        "RETURN_TYPES": return_types,
        "RETURN_NAMES": return_names,
        "FUNCTION": "execute",
        "CATEGORY": "DiffSynth/inference",
        "OUTPUT_NODE": True,
        "execute": execute,
    })


def generate_inference_nodes(pipeline_registry=PIPELINE_REGISTRY):
    nodes = {}
    for type_name, meta in pipeline_registry.items():
        node = _create_inference_node(type_name, meta)
        nodes[node.__name__] = node
    return nodes
