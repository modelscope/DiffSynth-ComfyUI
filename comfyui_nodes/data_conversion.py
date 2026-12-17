"""Convert ComfyUI inputs to pipeline arguments and results to node outputs."""

import json

import numpy as np
import torch
from PIL import Image

from .signature_parser import is_sequence_of, resolve_annotation, sequence_type


def _frame_to_pil(frame):
    return Image.fromarray((frame.clamp(0, 1).numpy() * 255).astype(np.uint8))


def _convert_image(name, value, kind):
    if isinstance(value, torch.Tensor):
        tensor = value.detach().cpu()
        if kind == "single":
            return _frame_to_pil(tensor[0] if tensor.ndim == 4 else tensor)
        frames = tensor.unsqueeze(0) if tensor.ndim == 3 else tensor
        value = [_frame_to_pil(frames[i]) for i in range(frames.shape[0])]
    elif isinstance(value, Image.Image) and kind != "single":
        value = [value]

    if kind == "single_or_list":
        if not value:
            raise ValueError(f"{name} received an empty image batch")
        return value[0] if len(value) == 1 else value
    return value


def _parse_sequence(value, container, element):
    if not isinstance(value, str):
        return tuple(value) if container is tuple and isinstance(value, (tuple, list)) else value

    if container is list and element is str:
        return [line.strip() for line in value.split("\n") if line.strip()] or None
    if container is list and element not in (int, float):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else [parsed]
        except (json.JSONDecodeError, TypeError):
            pass

    parts = [p.strip() for p in value.split(",") if p.strip()]
    if not parts:
        return None
    if element in (int, float):
        return container(map(element, parts))

    for cast in (int, float):
        try:
            return container(map(cast, parts))
        except ValueError:
            continue
    return container(parts)


def _to_reference_list(name, value):
    if isinstance(value, dict):
        if "waveform" not in value:
            return [value]
        if value.get("sample_rate") is None:
            raise ValueError(f"{name} audio input requires sample_rate")
        return [{"type": "audio", "audio": value["waveform"],
                 "sample_rate": value["sample_rate"]}]
    if isinstance(value, (list, tuple)) and all(isinstance(item, dict) for item in value):
        return list(value)
    images = _convert_image(name, value, "list")
    if isinstance(images, list) and all(isinstance(image, Image.Image) for image in images):
        return [{"type": "image", "image": image} for image in images]
    raise ValueError(f"Cannot convert {type(value).__name__} to references: expected an image, a list of images, "
                     f"an audio, or a list of reference dicts.")


def convert_parameter(name, value, annotation):
    if value is None:
        return None
    if name == "references" and is_sequence_of(annotation, dict):
        return _to_reference_list(name, value)
    inner, image_kind = resolve_annotation(annotation)
    if image_kind:
        return _convert_image(name, value, image_kind)
    container, element = sequence_type(inner)
    if container:
        return _parse_sequence(value, container, element)
    return value


def _to_image(value):
    if isinstance(value, Image.Image):
        if value.mode == "RGBA":
            array = np.asarray(value, dtype=np.float32) / 255.0
        else:
            array = np.asarray(value.convert("RGB"), dtype=np.float32) / 255.0
        return torch.from_numpy(array).unsqueeze(0)
    if isinstance(value, (list, tuple)) and value and isinstance(value[0], Image.Image):
        mode = "RGBA" if any(item.mode == "RGBA" for item in value) else "RGB"
        arrays = [np.asarray(item.convert(mode), dtype=np.float32) / 255.0 for item in value]
        return torch.from_numpy(np.stack(arrays))
    if isinstance(value, torch.Tensor):
        return value.float()
    return value


def _to_audio(value, sample_rate):
    if isinstance(value, dict):
        waveform = value.get("waveform", value.get("audios"))
        sample_rate = value.get("sample_rate", sample_rate)
    elif isinstance(value, torch.Tensor):
        waveform = value
    else:
        return value

    if sample_rate is None:
        raise ValueError("Cannot determine sample_rate for pipeline audio output")
    if isinstance(waveform, torch.Tensor):
        if waveform.ndim == 1:
            waveform = waveform.unsqueeze(0)  # [T] -> [C, T]
        if waveform.ndim == 2:
            waveform = waveform.unsqueeze(0)  # [C, T] -> [B, C, T]
    return {"waveform": waveform, "sample_rate": int(sample_rate)}


_AUDIO_MODEL_ATTRS = ("audio_vocoder", "audio_vae", "vocoder", "vae")
_AUDIO_RATE_ATTRS = ("output_sampling_rate", "sample_rate", "sampling_rate")


def _resolve_audio_sample_rate(pipe, meta):
    for model_attr in _AUDIO_MODEL_ATTRS:
        model = getattr(pipe, model_attr, None)
        for rate_attr in _AUDIO_RATE_ATTRS:
            rate = getattr(model, rate_attr, None)
            if isinstance(rate, int):
                return rate
    return meta.audio_sample_rate


def convert_pipeline_output(value, pipe, meta):
    if meta.output_type in ("image", "video"):
        return (_to_image(value),)
    sample_rate = _resolve_audio_sample_rate(pipe, meta)
    if meta.output_type == "audio":
        return (_to_audio(value, sample_rate),)
    if meta.output_type == "audio_video":
        if isinstance(value, tuple):
            return _to_image(value[0]), _to_audio(value[1], sample_rate)
        if isinstance(value, dict):
            video = value.get("video", value.get("images"))
            return _to_image(video), _to_audio(value.get("audio"), sample_rate)
        return value
    return (value,)
