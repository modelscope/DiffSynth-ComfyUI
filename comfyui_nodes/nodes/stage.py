import logging

from comfy_execution.graph_utils import ExecutionBlocker
from server import PromptServer

from .. import stage_store
from ..progress import defer_progress
from ..type_defs import ANY
from .pipeline_loader import refresh_stage_registration, release_stage_models

MISSING = object()


def _notify(event, payload):
    if PromptServer.instance.client_id is not None:
        PromptServer.instance.send_sync(event, payload, PromptServer.instance.client_id)


def _source_meta(prompt, unique_id):
    if not prompt or not unique_id:
        return {}
    link = prompt.get(unique_id, {}).get("inputs", {}).get("value")
    if not isinstance(link, list) or len(link) != 2 or not isinstance(link[0], str):
        return {}
    source = prompt.get(link[0], {})
    meta = {"source": f"{link[0]} ({source.get('class_type', '?')})"}
    for name, value in source.get("inputs", {}).items():
        if isinstance(value, (str, int, float, bool)):
            meta[name] = value
    return meta


class StageGateNode:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "stage": ("STRING", {"default": "stage_1", "tooltip": "Stage name. Takes are stored under output/diffsynth_stages/<stage>/."}),
                "value": (ANY, {"lazy": True}),
            },
            "optional": {
                "audio": ("AUDIO", {"forceInput": True, "lazy": True, "tooltip": "The sound a stage generated together with its frames. It is stored with the take and served back on the `audio` output, so a video stage stays one breakpoint."}),
                "note": ("STRING", {"multiline": True, "default": "", "tooltip": "Note stored with the take."}),
                "preview_fps": ("INT", {"default": 24, "min": 1, "max": 120, "step": 1, "tooltip": "Frame rate of the mp4 a multi-frame take is stored as. Keep it equal to the fps of the video saved downstream."}),
            },
            "hidden": {"unique_id": "UNIQUE_ID", "prompt": "PROMPT", "dynamic_prompt": "DYNPROMPT"},
        }

    RETURN_TYPES = (ANY, "AUDIO", "INT")
    RETURN_NAMES = ("value", "audio", "take_index")
    FUNCTION = "execute"
    CATEGORY = "DiffSynth/stage"
    OUTPUT_NODE = True

    @classmethod
    def IS_CHANGED(cls, stage="", **kwargs):
        return stage_store.take_count(stage), stage_store.selection_version

    @staticmethod
    def _recording(stage, prompt, unique_id, dynamic_prompt):
        return (not stage_store.accepted_take(stage)
                and stage_store.first_open_gate(prompt, dynamic_prompt) == unique_id)

    def check_lazy_status(self, stage="", value=None, audio=MISSING, **kwargs):
        if not self._recording(stage, kwargs.get("prompt"), kwargs.get("unique_id"), kwargs.get("dynamic_prompt")):
            return []
        needed = [] if value is not None else ["value"]
        if audio is None:
            needed.append("audio")
        if needed:
            defer_progress(kwargs.get("unique_id"))
        return needed

    def execute(self, stage, value=None, audio=None, note="", preview_fps=24,
                unique_id=None, prompt=None, dynamic_prompt=None):
        selected = stage_store.accepted_take(stage)
        if selected:
            release_stage_models(stage)
            entry = stage_store.take_entry(stage, selected)
            return {"result": (stage_store.load_take(stage, selected),
                               stage_store.load_take_audio(stage, selected), selected),
                    "ui": stage_store.preview_ui(stage, entry)}

        if not self._recording(stage, prompt, unique_id, dynamic_prompt):
            return {"result": ExecutionBlocker(None), "ui": {}}

        refresh_stage_registration(prompt)
        if value is None:
            raise ValueError(f"Stage '{stage}': nothing is connected to `value`.")
        entry = stage_store.record_take(stage, value, note=note, audio=audio,
                                        meta=_source_meta(prompt, unique_id), preview_fps=preview_fps)
        ui = stage_store.preview_ui(stage, entry)
        _notify("diffsynth_stage_take", {"stage": stage, "node_id": unique_id, "take": entry})

        logging.info(f"[DiffSynth Stage] {stage}: take {entry['index']} recorded, holding the next stages")
        _notify("diffsynth_stage_breakpoint", {"stage": stage, "node_id": unique_id, "take": entry["index"]})
        return {"result": ExecutionBlocker(None), "ui": ui}
