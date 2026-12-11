from .comfyui_nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

WEB_DIRECTORY = "./web"

# The breakpoint panel reads every stage over /diffsynth_stages/*, and importing the module is what
# registers those routes - nothing else does. Wrapped, because a broken stage API must only cost the
# panel: without this import the panel sees 404, falls back to an empty manifest and shows
# "0 takes" even though takes are on disk.
try:
    from .comfyui_nodes import routes  # noqa: F401
except Exception as error:
    print(f"[DiffSynth-ComfyUI] Stage routes not registered, the breakpoint panel will show no "
          f"takes: {error}")

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]