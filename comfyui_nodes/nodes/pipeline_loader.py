import torch
from weakref import WeakKeyDictionary, ref
from .. import stage_store
from ..pipeline_registry import PIPELINE_REGISTRY, get_pipeline_class, get_from_pretrained_extra_params
from ..type_defs import MODEL_CONFIG, MODEL_CONFIG_LIST, PIPE, VRAM_LIMIT

_STAGE_PIPES = WeakKeyDictionary()
_PIPE_NODES = WeakKeyDictionary()
_RELEASE_VERSION = {}


def _dtype(name):
    return {"float16": torch.float16, "bfloat16": torch.bfloat16, "float32": torch.float32}[name]


def _release_pipe(pipe):
    del _STAGE_PIPES[pipe]
    node_id = _PIPE_NODES.pop(pipe, None)
    if node_id is not None:
        _RELEASE_VERSION[node_id] = _RELEASE_VERSION.get(node_id, 0) + 1
    if getattr(pipe, "vram_management_enabled", False):
        pipe.load_models_to_device([])
    else:
        pipe.to("cpu")
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _all_stages():
    return {name for stages in _STAGE_PIPES.values() for name in stages}


def release_stage_models(stage):
    if stage_store is None:
        return
    stage = stage_store.normalize_stage(stage)
    for pipe, stages in list(_STAGE_PIPES.items()):
        stages.discard(stage)
        if not stages:
            _release_pipe(pipe)


def refresh_stage_registration(prompt):
    if stage_store is None:
        return
    for pipe, node_id in list(_PIPE_NODES.items()):
        if pipe not in _STAGE_PIPES or node_id is None:
            continue
        stages = {stage_store.normalize_stage(name)
                  for name in stage_store.gate_stages(prompt, node_id) if str(name).strip()}
        if stages:
            _STAGE_PIPES[pipe] = stages
        else:
            _STAGE_PIPES.pop(pipe, None)
            _PIPE_NODES.pop(pipe, None)


def generate_loader_nodes():
    nodes = {}
    for type_name in PIPELINE_REGISTRY:
        extra_params = get_from_pretrained_extra_params(type_name)

        required = {
            "torch_dtype": (["bfloat16", "float16", "float32"], {"default": "bfloat16"}),
            "device": (["cuda", "cpu"], {"default": "cuda"}),
            "model_configs": (MODEL_CONFIG_LIST,),
        }
        optional = {}
        for name, type_str, default in extra_params:
            if type_str == "MODEL_CONFIG":
                optional[name] = (MODEL_CONFIG,)
            elif type_str == "BOOLEAN":
                optional[name] = ("BOOLEAN", {"default": default})
            elif type_str == "FLOAT":
                optional[name] = ("FLOAT", {"default": default, "min": 0.0, "max": 10.0, "step": 0.1})
            else:
                optional[name] = ("STRING", {"default": default})
        optional["vram_limit"] = (VRAM_LIMIT,)

        param_names = [name for name, _, _ in extra_params]

        def init(self):
            self.pipe_ref = None

        def execute(self, model_configs, torch_dtype="bfloat16", device="cuda", vram_limit=0.0,
                    unique_id=None, graph=None, _type_name=type_name, _param_names=param_names, **kwargs):
            previous = self.pipe_ref() if self.pipe_ref is not None else None
            if previous is not None and previous in _STAGE_PIPES:
                _release_pipe(previous)
            stages = set()
            if stage_store is not None:
                stages = {stage_store.normalize_stage(name)
                          for name in stage_store.gate_stages(graph, unique_id) if str(name).strip()}
            if stages:
                for name in _all_stages():
                    if stage_store.accepted_take(name):
                        release_stage_models(name)
            cls = get_pipeline_class(_type_name)
            call_kwargs = {
                "torch_dtype": _dtype(torch_dtype),
                "device": device,
                "model_configs": model_configs,
                "vram_limit": vram_limit,
            }
            for name in _param_names:
                if name in kwargs and kwargs[name] is not None:
                    call_kwargs[name] = kwargs[name]
            pipe = cls.from_pretrained(**call_kwargs)
            if stages:
                _STAGE_PIPES[pipe] = stages
                _PIPE_NODES[pipe] = unique_id
                self.pipe_ref = ref(pipe)
            return (pipe,)

        @classmethod
        def IS_CHANGED(cls, unique_id=None, **kwargs):
            return _RELEASE_VERSION.get(unique_id, 0)

        def input_types(cls, _required=required, _optional=optional):
            return {"required": _required, "optional": _optional,
                    "hidden": {"unique_id": "UNIQUE_ID", "graph": "PROMPT"}}

        node_name = f"DiffSynth{type_name}Loader"
        node_class = type(node_name, (), {
            "__init__": init,
            "INPUT_TYPES": classmethod(input_types),
            "RETURN_TYPES": (PIPE,),
            "RETURN_NAMES": ("pipe",),
            "FUNCTION": "execute",
            "CATEGORY": "DiffSynth/loader",
            "IS_CHANGED": IS_CHANGED,
            "execute": execute,
        })
        nodes[node_name] = node_class
    return nodes
