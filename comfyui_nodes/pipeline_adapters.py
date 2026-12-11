from inspect import signature
from math import isfinite

from PIL import Image
from torch.nn.functional import pad

from diffsynth.pipelines.magi2 import Magi2Pipeline
from diffsynth.pipelines.vidu_s3 import AUDIO_SAMPLE_RATE, ViduS3AvatarPipeline
from diffsynth.pipelines.vidu_s3_editing import ViduS3EditingPipeline
from diffsynth.utils.data.audio import convert_to_mono, convert_to_stereo, resample_waveform

try:
    from diffsynth.pipelines.ideogram4_6 import Ideogram4_6Pipeline
except ImportError:
    Ideogram4_6Pipeline = None


class Magi2ComfyPipeline(Magi2Pipeline):
    @staticmethod
    def from_pretrained(torch_dtype, device, model_configs, tokenizer_config=None, vram_limit=None):
        tokenizer = {} if tokenizer_config is None else {"tokenizer_config": tokenizer_config}
        return Magi2Pipeline.from_pretrained(
            torch_dtype=torch_dtype, device=device, model_configs=model_configs, vram_limit=vram_limit, **tokenizer,
        )


class _ComfyPipelineAdapter:
    def __init__(self, pipeline):
        self.pipeline = pipeline

    def __getattr__(self, name):
        return getattr(self.pipeline, name)

    @classmethod
    def from_pretrained(cls, torch_dtype, device, model_configs, tokenizer_config=None, vram_limit=None):
        return cls(cls.pipeline_class.from_pretrained(
            torch_dtype=torch_dtype, device=device, model_configs=model_configs,
            tokenizer_config=tokenizer_config, vram_limit=vram_limit,
        ))


class ViduS3AvatarComfyPipeline(_ComfyPipelineAdapter):
    pipeline_class = ViduS3AvatarPipeline

    def __call__(self, prompts: list[str], time_ranges: list[tuple[float, float]],
                 first_frame: Image.Image, audio: dict, reference_images: list[Image.Image] = None,
                 duration: float = 10, height: int = 512, width: int = 512, seed: int = 42,
                 kv_compress_config: list = None):
        waveform = audio["waveform"]
        if waveform.shape[-2] > 2:
            waveform = convert_to_mono(waveform)
        waveform = convert_to_stereo(resample_waveform(waveform, audio["sample_rate"], AUDIO_SAMPLE_RATE))
        options = {"kv_compress_config": kv_compress_config} if kv_compress_config else {}
        if reference_images:
            if "references" in signature(self.pipeline.__call__).parameters:
                options["references"] = [reference_images]
            else:
                options["reference_images"] = reference_images
        frames = self.pipeline(
            prompts=prompts, time_ranges=time_ranges, first_frame=first_frame, audio=waveform,
            duration=duration, height=height, width=width, seed=seed, **options,
        )
        # Match the Studio example's one-frame audio lead-in at 24 fps.
        samples_per_frame = AUDIO_SAMPLE_RATE // 24
        length = len(frames) * samples_per_frame
        waveform = pad(waveform, (samples_per_frame, max(0, length - samples_per_frame - waveform.shape[-1])))
        return frames, {"waveform": waveform[..., :length].cpu(), "sample_rate": AUDIO_SAMPLE_RATE}


class ViduS3EditingComfyPipeline(_ComfyPipelineAdapter):
    pipeline_class = ViduS3EditingPipeline

    def __call__(self, prompt: str, video: list[Image.Image], reference_images: list[Image.Image] = None,
                 height: int = 512, width: int = 512, seed: int = 42, kv_compress_config: list = None,
                 source_fps: float = None):
        if source_fps is not None and (not isfinite(source_fps) or source_fps <= 0):
            raise ValueError("Source video FPS must be a positive number.")
        if video and source_fps is not None and source_fps != 24:
            stride = source_fps / 24
            frame_count = max(1, round(len(video) / stride))
            video = [video[min(round(index * stride), len(video) - 1)] for index in range(frame_count)]
        options = {"kv_compress_config": kv_compress_config} if kv_compress_config else {}
        return self.pipeline(prompt=prompt, video=video, reference_images=reference_images,
                             height=height, width=width, seed=seed, **options)


if Ideogram4_6Pipeline is not None:
    class Ideogram46ComfyPipeline(_ComfyPipelineAdapter):
        pipeline_class = Ideogram4_6Pipeline

        def __call__(self, prompt: str = "", negative_prompt: str = "", cfg_scale: float = 1.0,
                     edit_image: list[Image.Image] = None, input_image: Image.Image = None,
                     denoising_strength: float = 1.0, height: int = None, width: int = None,
                     seed: int = None, num_inference_steps: int = 12):
            return self.pipeline(
                prompt=prompt, negative_prompt=negative_prompt, cfg_scale=cfg_scale,
                edit_image=edit_image, input_image=input_image, denoising_strength=denoising_strength,
                height=height, width=width, seed=seed, num_inference_steps=num_inference_steps,
            )
