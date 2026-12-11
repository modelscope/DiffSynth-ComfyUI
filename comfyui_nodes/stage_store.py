import json
import os
import re
import shutil
import time
from fractions import Fraction
from weakref import WeakKeyDictionary

import folder_paths
import numpy as np
import torch
from comfy_execution.graph_utils import is_link
from PIL import Image


KIND_IMAGE = "IMAGE"
KIND_AUDIO = "AUDIO"
KIND_TEXT = "TEXT"

GATE_CLASS_TYPE = "DiffSynthStageGate"
STORE_DIRNAME = "diffsynth_stages"
MANIFEST_NAME = "manifest.json"
# A take is stored as the media file itself: png for a single frame, mp4 for a sequence, flac for
# audio. That one file is both the panel preview and the payload the next stage reads back, so a
# stage directory only ever holds what that stage produced. A clip recorded together with its sound
# keeps the sound inside the same mp4, so a video stage is one file rather than a clip plus a track.
# H.264 at crf 12 measures ~43 dB PSNR against the raw frames - visually transparent, and roughly
# 250x smaller than the frames.
VIDEO_CRF = 12
VIDEO_SUFFIXES = (".mp4", ".webm", ".mkv", ".mov")
_UNSAFE = re.compile(r"[^\w.\- ]")
selection_version = 0
_recording_gates = WeakKeyDictionary()


def store_root():
    return os.path.join(folder_paths.get_output_directory(), STORE_DIRNAME)


def normalize_stage(stage):
    name = _UNSAFE.sub("_", str(stage)).strip(" .")[:96]
    if not name:
        raise ValueError(f"Invalid stage name {stage!r}.")
    return name


def stage_dir(stage):
    return os.path.join(store_root(), normalize_stage(stage))


def stage_subfolder(stage):
    return os.path.join(STORE_DIRNAME, normalize_stage(stage))


def stage_names():
    root = store_root()
    if not os.path.isdir(root):
        return []
    return sorted(name for name in os.listdir(root) if os.path.isfile(os.path.join(root, name, MANIFEST_NAME)))


def read_manifest(stage):
    path = os.path.join(stage_dir(stage), MANIFEST_NAME)
    if not os.path.isfile(path):
        return {"takes": [], "accepted": None}
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    data.setdefault("takes", [])
    data.setdefault("accepted", None)
    return data


def write_manifest(stage, data):
    os.makedirs(stage_dir(stage), exist_ok=True)
    path = os.path.join(stage_dir(stage), MANIFEST_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def take_count(stage):
    return len(read_manifest(stage)["takes"])


def take_entry(stage, index):
    takes = read_manifest(stage)["takes"]
    if not 1 <= int(index) <= len(takes):
        raise ValueError(f"Stage '{stage}' has no take {index} (1..{len(takes)}).")
    return takes[int(index) - 1]


def accepted_take(stage):
    return read_manifest(stage)["accepted"]


def set_accepted(stage, take):
    global selection_version
    data = read_manifest(stage)
    if take == -1:
        take = len(data["takes"])
    if not 1 <= take <= len(data["takes"]):
        raise ValueError(f"Stage '{stage}' has no take {take} (1..{len(data['takes'])}).")
    data["accepted"] = take
    write_manifest(stage, data)
    selection_version += 1
    return take


def clear_accepted(stage, downstream=()):
    global selection_version
    for name in (stage, *downstream):
        data = read_manifest(name)
        if data["accepted"] is not None:
            data["accepted"] = None
            write_manifest(name, data)
            selection_version += 1


def _is_open(node):
    inputs = node.get("inputs") or {}
    stage = inputs.get("stage")
    if not isinstance(stage, str) or accepted_take(stage):
        return False
    take = inputs.get("take", -1)
    return is_link(take) or int(take) <= 0


def first_open_gate(prompt, dynamic_prompt=None):
    if dynamic_prompt is not None and dynamic_prompt in _recording_gates:
        return _recording_gates[dynamic_prompt]
    gate = None
    for uid, node in (prompt or {}).items():
        if node.get("class_type") == GATE_CLASS_TYPE and _is_open(node):
            gate = uid
            break
    if dynamic_prompt is not None:
        _recording_gates[dynamic_prompt] = gate
    return gate


def first_open_stage(prompt, dynamic_prompt=None):
    uid = first_open_gate(prompt, dynamic_prompt)
    return None if uid is None else prompt[uid]["inputs"]["stage"]


def _consumers(prompt):
    consumers = {}
    for uid, node in (prompt or {}).items():
        for value in (node.get("inputs") or {}).values():
            if is_link(value):
                consumers.setdefault(value[0], []).append(uid)
    return consumers


def gate_stages(prompt, node_id):
    consumers = _consumers(prompt)
    stages, visited, pending = set(), set(), list(consumers.get(node_id, []))
    while pending:
        uid = pending.pop()
        if uid in visited:
            continue
        visited.add(uid)
        node = (prompt or {}).get(uid) or {}
        if node.get("class_type") == GATE_CLASS_TYPE:
            stage = (node.get("inputs") or {}).get("stage")
            if isinstance(stage, str):
                stages.add(stage)
        else:
            pending.extend(consumers.get(uid, []))
    return stages


def clear_stage(stage, downstream=()):
    global selection_version
    clear_accepted(stage, downstream)
    shutil.rmtree(stage_dir(stage), ignore_errors=True)
    selection_version += 1


def detect_kind(value):
    if isinstance(value, torch.Tensor):
        return KIND_IMAGE
    if isinstance(value, dict) and "waveform" in value:
        return KIND_AUDIO
    if isinstance(value, str):
        return KIND_TEXT
    return None


def _result(stage, filename):
    return {"filename": filename, "subfolder": stage_subfolder(stage), "type": "output"}


def _write_image(stage, images, index, preview_fps, audio=None):
    from comfy_api.latest import InputImpl, Types

    tensor = images.detach().to(torch.float32).cpu().contiguous()
    if tensor.shape[0] > 1:
        name = f"take_{index:04d}.mp4"
        frame_rate = Fraction(int(round(float(preview_fps))) or 24).limit_denominator(1000)
        # The sound rides inside the clip: save_to() muxes it as AAC, and get_components() hands it
        # back when the next stage asks for audio. save_to() encodes only the first batch item, so a
        # multi-clip AUDIO keeps its own file instead of losing clips silently.
        muxed = audio is not None and audio["waveform"].shape[0] == 1
        clip = InputImpl.VideoFromComponents(Types.VideoComponents(
            images=tensor, frame_rate=frame_rate, audio=audio if muxed else None))
        clip.save_to(os.path.join(stage_dir(stage), name), format=Types.VideoContainer.MP4,
                     codec=Types.VideoCodec.H264, crf=VIDEO_CRF, preset="slow")
        return [name], [name], muxed

    name = f"take_{index:04d}.png"
    array = (tensor[0].numpy() * 255.0).round().clip(0, 255).astype(np.uint8)
    Image.fromarray(array).save(os.path.join(stage_dir(stage), name))
    return [name], [name], False


def _write_audio(stage, audio, name):
    from comfy_api.latest import UI, io

    waveform = audio["waveform"].detach().to(torch.float32).cpu().contiguous()
    sample_rate = int(audio["sample_rate"])
    # FLAC keeps the waveform within 1.5e-5 of the source, and save_audio writes one file per batch
    # item. The files double as the preview and as the payload the next stage reads back.
    results = UI.AudioSaveHelper.save_audio(
        {"waveform": waveform, "sample_rate": sample_rate},
        filename_prefix=os.path.join(stage_subfolder(stage), name),
        folder_type=io.FolderType.output, cls=None, format="flac")
    previews = [result["filename"] for result in results]
    return previews, previews


def _read_image(path):
    if path.endswith(".safetensors"):
        # Takes recorded before payloads became the media file itself.
        from safetensors.torch import load_file

        return load_file(path)["images"].to(torch.float32)
    if os.path.splitext(path)[1].lower() in VIDEO_SUFFIXES:
        from comfy_api.latest import InputImpl

        return InputImpl.VideoFromFile(path).get_components().images.to(torch.float32)
    array = np.asarray(Image.open(path).convert("RGB"), dtype=np.float32) / 255.0
    return torch.from_numpy(array).unsqueeze(0)


def _read_audio(path):
    from comfy_extras.nodes_audio import load as load_audio_file

    if path.endswith(".safetensors"):
        from safetensors import safe_open

        with safe_open(path, framework="pt", device="cpu") as handle:
            return {"waveform": handle.get_tensor("waveform"),
                    "sample_rate": int(handle.metadata()["sample_rate"])}
    waveform, sample_rate = load_audio_file(path)
    return {"waveform": waveform.unsqueeze(0), "sample_rate": sample_rate}


def _read_video_audio(path):
    from comfy_api.latest import InputImpl

    audio = InputImpl.VideoFromFile(path).get_components().audio
    if audio is None:
        return None
    return {"waveform": audio["waveform"], "sample_rate": int(audio["sample_rate"])}


def _read_take_audio(stage, entry, key):
    names = entry.get(key + "s") or ([entry[key]] if entry.get(key) else [])
    if not names and key == "audio_payload":
        names = [entry["audio"]] if entry.get("audio") else []
    if not names:
        # A clip take carries its sound inside its own mp4; takes recorded before that are still
        # found through the names above.
        payload = entry.get("payload") or ""
        if os.path.splitext(payload)[1].lower() in VIDEO_SUFFIXES:
            return _read_video_audio(os.path.join(stage_dir(stage), payload))
        return None
    clips = [_read_audio(os.path.join(stage_dir(stage), name)) for name in names]
    return {"waveform": torch.cat([clip["waveform"] for clip in clips], dim=0),
            "sample_rate": clips[0]["sample_rate"]}


def _write_text(stage, text, index):
    payload = f"take_{index:04d}.txt"
    with open(os.path.join(stage_dir(stage), payload), "w", encoding="utf-8") as handle:
        handle.write(str(text))
    return [payload], []


def record_take(stage, value, note="", meta=None, preview_fps=24, audio=None):
    os.makedirs(stage_dir(stage), exist_ok=True)
    resolved = detect_kind(value)
    if resolved is None:
        raise ValueError(f"Stage '{stage}': cannot store a value of type {type(value).__name__}.")
    data = read_manifest(stage)
    index = len(data["takes"]) + 1
    if resolved == KIND_IMAGE:
        payloads, previews, muxed = _write_image(stage, value, index, preview_fps, audio)
    elif resolved == KIND_AUDIO:
        payloads, previews = _write_audio(stage, value, f"take_{index:04d}")
        muxed = False
    else:
        payloads, previews = _write_text(stage, value, index)
        muxed = False
    audio_payloads, audio_previews = ((None, []) if audio is None or muxed
                                      else _write_audio(stage, audio, f"take_{index:04d}_audio"))
    entry = {
        "index": index,
        "kind": resolved,
        "payload": payloads[0],
        "payloads": payloads,
        "previews": previews,
        "audio": audio_previews[0] if audio_previews else None,
        "audio_payload": audio_payloads[0] if audio_payloads else None,
        "audio_payloads": audio_payloads or [],
        "note": str(note or ""),
        "meta": {str(key): str(item) for key, item in (meta or {}).items()},
        "created": time.time(),
    }
    data["takes"].append(entry)
    write_manifest(stage, data)
    return entry


def load_take(stage, index):
    entry = take_entry(stage, index)
    resolved = entry["kind"]
    if resolved == KIND_IMAGE:
        return _read_image(os.path.join(stage_dir(stage), entry["payload"]))
    if resolved == KIND_AUDIO:
        return _read_take_audio(stage, entry, "payload")
    with open(os.path.join(stage_dir(stage), entry["payload"]), encoding="utf-8") as handle:
        return handle.read()


def load_take_audio(stage, index):
    return _read_take_audio(stage, take_entry(stage, index), "audio_payload")


def preview_ui(stage, entry):
    results = [_result(stage, name) for name in entry["previews"]]
    if entry["kind"] == KIND_AUDIO:
        return {"audio": results}
    animated = os.path.splitext(entry["payload"])[1].lower() in VIDEO_SUFFIXES
    return {"images": results, "animated": (animated,)}
