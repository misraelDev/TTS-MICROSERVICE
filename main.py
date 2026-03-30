from __future__ import annotations

import io
import os
import tempfile
from functools import lru_cache
from typing import Literal, Optional, Any, Callable

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool


class TTSRequest(BaseModel):
  text: str = Field(..., min_length=1, max_length=3000)
  modelVariant: Literal["turbo", "multilingual", "original"] = "multilingual"
  languageId: Optional[str] = None
  referenceAudioPath: Optional[str] = None

  # Only used for the "original" variant (if supported by chatterbox)
  exaggeration: Optional[float] = None
  cfg_weight: Optional[float] = None


app = FastAPI(title="Chatterbox TTS Microservice")

app.add_middleware(
  CORSMiddleware,
  allow_origins=["*"],
  allow_credentials=True,
  allow_methods=["*"],
  allow_headers=["*"],
)


def _resolve_reference_audio_path(reference_audio_path: Optional[str]) -> Optional[str]:
  if not reference_audio_path:
    return None

  if os.path.isabs(reference_audio_path):
    return reference_audio_path

  base_dir = os.getenv("CHATTERBOX_REFERENCE_DIR", "audio_prompts")
  # Resolve relative paths from the microservice working directory
  return os.path.join(base_dir, reference_audio_path)


def _pick_device() -> str:
  # Default to CUDA if available; otherwise CPU.
  try:
    import torch  # type: ignore

    if torch.cuda.is_available():
      return "cuda"
  except Exception:
    pass
  return os.getenv("CHATTERBOX_DEVICE", "cpu")


@lru_cache(maxsize=1)
def _get_turbo_model() -> Any:
  from chatterbox.tts_turbo import ChatterboxTurboTTS

  device = _pick_device()
  return ChatterboxTurboTTS.from_pretrained(device=device)


@lru_cache(maxsize=1)
def _get_multilingual_model() -> Any:
  from chatterbox.mtl_tts import ChatterboxMultilingualTTS

  device = _pick_device()
  return ChatterboxMultilingualTTS.from_pretrained(device=device)


@lru_cache(maxsize=1)
def _get_original_model() -> Any:
  from chatterbox.tts import ChatterboxTTS

  device = _pick_device()
  return ChatterboxTTS.from_pretrained(device=device)


def _generate_wav_bytes(
  wav_tensor_or_array: Any,
  sample_rate: int,
) -> bytes:
  # We save to a temp WAV file because torchaudio.save is the most reliable way here.
  import torch  # type: ignore
  import torchaudio  # type: ignore

  # Ensure it's a tensor-like type torchaudio can serialize.
  if not isinstance(wav_tensor_or_array, (torch.Tensor,)):
    try:
      wav_tensor_or_array = torch.as_tensor(wav_tensor_or_array)
    except Exception:
      pass

  if isinstance(wav_tensor_or_array, torch.Tensor):
    # torchaudio.save typically expects shape [channels, time]
    if wav_tensor_or_array.dim() == 1:
      wav_tensor_or_array = wav_tensor_or_array.unsqueeze(0)

  tmp_fd, tmp_path = tempfile.mkstemp(suffix=".wav")
  os.close(tmp_fd)
  try:
    torchaudio.save(tmp_path, wav_tensor_or_array, sample_rate)
    with open(tmp_path, "rb") as f:
      return f.read()
  finally:
    try:
      os.remove(tmp_path)
    except OSError:
      pass


def _call_generate(
  generate_fn: Callable[..., Any],
  *,
  text: str,
  reference_audio_path: Optional[str],
  modelVariant: TTSRequest["modelVariant"],
  languageId: Optional[str],
  exaggeration: Optional[float],
  cfg_weight: Optional[float],
) -> Any:
  # Turbo: requires reference audio prompt path
  if modelVariant == "turbo":
    if not reference_audio_path:
      raise HTTPException(status_code=400, detail="referenceAudioPath is required for turbo")
    return generate_fn(text, audio_prompt_path=reference_audio_path)

  # Multilingual: uses language_id
  if modelVariant == "multilingual":
    if not languageId:
      raise HTTPException(status_code=400, detail="languageId is required for multilingual")
    return generate_fn(text, language_id=languageId)

  # Original: can optionally use reference audio prompt. README also mentions CFG/exaggeration controls.
  kwargs: dict[str, Any] = {}
  if reference_audio_path:
    kwargs["audio_prompt_path"] = reference_audio_path
  if exaggeration is not None:
    kwargs["exaggeration"] = exaggeration
  if cfg_weight is not None:
    kwargs["cfg_weight"] = cfg_weight

  # Be tolerant to chatterbox version differences (some args might not be supported).
  try:
    return generate_fn(text, **kwargs)
  except TypeError:
    if kwargs:
      return generate_fn(text)
    raise


@app.post("/tts")
async def tts(req: TTSRequest) -> Response:
  if not req.text.strip():
    raise HTTPException(status_code=400, detail="text is empty")

  reference_audio_path = _resolve_reference_audio_path(req.referenceAudioPath)

  try:
    if req.modelVariant == "turbo":
      model = _get_turbo_model()
      wav = await run_in_threadpool(
        _call_generate,
        model.generate,
        text=req.text,
        reference_audio_path=reference_audio_path,
        modelVariant=req.modelVariant,
        languageId=req.languageId,
        exaggeration=req.exaggeration,
        cfg_weight=req.cfg_weight,
      )
      sample_rate = int(getattr(model, "sr", 24000))
      wav_bytes = _generate_wav_bytes(wav, sample_rate)

    elif req.modelVariant == "multilingual":
      model = _get_multilingual_model()
      wav = await run_in_threadpool(
        _call_generate,
        model.generate,
        text=req.text,
        reference_audio_path=reference_audio_path,
        modelVariant=req.modelVariant,
        languageId=req.languageId,
        exaggeration=req.exaggeration,
        cfg_weight=req.cfg_weight,
      )
      sample_rate = int(getattr(model, "sr", 24000))
      wav_bytes = _generate_wav_bytes(wav, sample_rate)

    else:
      model = _get_original_model()
      wav = await run_in_threadpool(
        _call_generate,
        model.generate,
        text=req.text,
        reference_audio_path=reference_audio_path,
        modelVariant=req.modelVariant,
        languageId=req.languageId,
        exaggeration=req.exaggeration,
        cfg_weight=req.cfg_weight,
      )
      sample_rate = int(getattr(model, "sr", 24000))
      wav_bytes = _generate_wav_bytes(wav, sample_rate)

  except HTTPException:
    raise
  except Exception as e:
    raise HTTPException(status_code=500, detail=f"TTS generation failed: {e}")

  headers = {
    "Content-Type": "audio/wav",
    "Content-Disposition": 'inline; filename="chatterbox.wav"',
  }
  return Response(content=wav_bytes, media_type="audio/wav", headers=headers)


@app.get("/health")
async def health() -> dict[str, str]:
  return {"ok": "true"}

