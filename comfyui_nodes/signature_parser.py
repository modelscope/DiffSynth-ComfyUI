"""Map pipeline signatures to ordered ComfyUI inputs."""

import inspect
import types
from typing import Literal, Union, get_args, get_origin
from PIL import Image


_EXCLUDED = {
    "self", "progress_bar_cmd", "tqdm",
    "lora", "negative_lora", "positive_only_lora",
    "rand_device", "output_type",
    "kv_cache", "negative_kv_cache",
    "extra_text_embedding", "negative_extra_text_embedding",
    "residual", "negative_residual",
    "tea_cache_model_id",
    "on_token",
}


PRIMARY_INPUT_NAMES = (
    "prompt",
    "lyrics",
    "seed",
    "num_inference_steps",
    "height",
    "width",
)


_MULTILINE_STRING_NAMES = {"prompt", "negative_prompt", "lyrics"}


def is_sequence_of(annotation, element):
    args = get_args(annotation)
    return get_origin(annotation) in (list, tuple) and len(args) == 1 and args[0] is element


def resolve_annotation(annotation):
    args = get_args(annotation) if get_origin(annotation) in (Union, types.UnionType) else ()
    if args:
        for scalar in (str, int, float, bool):
            if scalar in args:
                return scalar, None
        annotation = next((arg for arg in args if arg is not type(None)), annotation)

    if annotation is not Image.Image and not is_sequence_of(annotation, Image.Image):
        return annotation, None
    if Image.Image in args and any(is_sequence_of(arg, Image.Image) for arg in args):
        return annotation, "single_or_list"
    return annotation, "single" if annotation is Image.Image else "list"


def sequence_type(annotation):
    """Return the container and its common element type, if known."""
    container = get_origin(annotation) or annotation
    if container not in (list, tuple):
        return None, None
    args = get_args(annotation)
    if not args or (container is tuple and any(arg is not args[0] for arg in args)):
        return container, None
    return container, args[0]


def _int_options(name, default):
    maximum = {"num_frames": 1000, "num_inference_steps": 200}
    options = {"default": default, "min": 0, "max": 2**32 - 1, "step": 1}
    if name in ("width", "height"):
        options.update(min=64, max=4096)
    elif name in maximum:
        options.update(min=1, max=maximum[name])
    elif name == "seed":
        options["control_after_generate"] = True
    return options


def literal_none_option(annotation):
    """Use a distinct label even when "None" is itself a valid string choice."""
    label = "None"
    while label in get_args(annotation):
        label = f"({label})"
    return label


def _input_for(name, annotation, default):
    empty = inspect.Parameter.empty
    missing = default is empty or default is None
    if name == "value_controller_inputs":
        return ("*", {})
    if get_origin(annotation) is Literal:
        choices = [str(v) for v in get_args(annotation)]
        if default is None:
            label = literal_none_option(annotation)
            return ([*choices, label], {"default": label})
        return (choices, {"default": choices[0] if default is empty else str(default)})

    inner, image_kind = resolve_annotation(annotation)
    if image_kind:
        return ("IMAGE", {})
    if inner is empty:
        inner = str if default is empty else next(
            (t for t in (bool, int, float, str) if isinstance(default, t)), None
        )

    if inner is str:
        return ("STRING", {"default": "" if missing else str(default), "multiline": name in _MULTILINE_STRING_NAMES})
    if inner is bool:
        return ("BOOLEAN", {"default": False if missing else default})
    if inner is int:
        fallback = 1024 if name in ("width", "height") else 0
        return ("INT", _int_options(name, fallback if missing else default))
    if inner is float:
        step = 1.0 if name in ("wantodance_fps", "max_audio_duration") else 0.1
        return ("FLOAT", {"default": 0.0 if missing else default, "min": 0.0, "max": 10000.0, "step": step})

    container, element = sequence_type(inner)
    value = "" if missing else default
    if container is tuple or (container is list and element in (int, float, str)):
        multiline = container is list and element is str
        if isinstance(value, (list, tuple)):
            value = ("\n" if multiline else ",").join(map(str, value))
        return ("STRING", {"default": str(value), "multiline": multiline})
    if inner is list or (container is list and (element is tuple or get_origin(element) is tuple)):
        return ("STRING", {"default": str(value), "multiline": True})
    return ("*", {})


def parse_call_signature(pipeline_class, pipeline_type):
    required = {}
    optional = {}
    for name, parameter in inspect.signature(pipeline_class.__call__).parameters.items():
        if name in _EXCLUDED or parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD):
            continue

        spec = _input_for(name, parameter.annotation, parameter.default)
        if name in PRIMARY_INPUT_NAMES:
            required[name] = spec
            continue

        widget, options = spec
        if parameter.default is None and widget in ("INT", "FLOAT", "STRING", "BOOLEAN"):
            options["forceInput"] = True
        optional[name] = spec

    return {name: required[name] for name in PRIMARY_INPUT_NAMES if name in required}, optional
