from aiohttp import web
from server import PromptServer

from . import stage_store

routes = PromptServer.instance.routes


@routes.get("/diffsynth_stages")
async def list_stages(request):
    return web.json_response({"stages": stage_store.stage_names()})


@routes.get("/diffsynth_stages/{stage}")
async def get_stage(request):
    stage = stage_store.normalize_stage(request.match_info["stage"])
    if stage not in stage_store.stage_names():
        return web.json_response({"takes": [], "accepted": None})
    manifest = stage_store.read_manifest(stage)
    manifest["subfolder"] = stage_store.stage_subfolder(stage)
    return web.json_response(manifest)


@routes.post("/diffsynth_stages/{stage}/accept")
async def accept_take(request):
    stage = stage_store.normalize_stage(request.match_info["stage"])
    if stage not in stage_store.stage_names():
        return web.json_response({"error": f"unknown stage '{stage}'"}, status=404)
    try:
        payload = await request.json()
        accepted = stage_store.set_accepted(stage, int(payload.get("take", -1)))
        for name in payload.get("downstream", []):
            stage_store.clear_accepted(name)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    PromptServer.instance.send_sync("diffsynth_stage_accepted", {"stage": stage, "take": accepted})
    return web.json_response({"stage": stage, "accepted": accepted})


@routes.post("/diffsynth_stages/{stage}/clear")
async def clear_stage(request):
    stage = stage_store.normalize_stage(request.match_info["stage"])
    if stage not in stage_store.stage_names():
        return web.json_response({"error": f"unknown stage '{stage}'"}, status=404)
    payload = await request.json() if request.can_read_body else {}
    stage_store.clear_stage(stage, payload.get("downstream", []))
    PromptServer.instance.send_sync("diffsynth_stage_cleared", {"stage": stage})
    return web.json_response({"stage": stage, "takes": 0, "accepted": None})


@routes.post("/diffsynth_stages/{stage}/reopen")
async def reopen_stage(request):
    stage = stage_store.normalize_stage(request.match_info["stage"])
    if stage not in stage_store.stage_names():
        return web.json_response({"error": f"unknown stage '{stage}'"}, status=404)
    payload = await request.json() if request.can_read_body else {}
    stage_store.clear_accepted(stage, payload.get("downstream", []))
    PromptServer.instance.send_sync("diffsynth_stage_reopened", {"stage": stage})
    return web.json_response({"stage": stage, "accepted": None})
