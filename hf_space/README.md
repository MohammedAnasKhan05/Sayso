---
title: Sayso Inference
colorFrom: green
colorTo: yellow
sdk: gradio
sdk_version: "5.29.0"
python_version: "3.12"
app_file: app.py
pinned: false
short_description: Sayso Faster-Whisper CPU + Qwen3-TTS ZeroGPU inference API
---

# Sayso Inference Space (Phase 1)

Standalone Hugging Face **ZeroGPU Gradio Space** hosting both Sayso AI models cleanly separated from the Render backend:

- **Faster-Whisper (`small`, CPU, `int8`)** — runs strictly outside `@spaces.GPU` so transcription consumes **0 seconds** of ZeroGPU allocation.
- **Qwen3-TTS-12Hz-1.7B-CustomVoice (`cuda:0`, `bfloat16`, `sdpa` with `eager` fallback)** — loaded once at module startup per ZeroGPU startup emulation; ONLY synthesis executes inside `@spaces.GPU(duration=ZEROGPU_TTS_DURATION)`.

No transcripts or audio outputs are fabricated on errors.

## Authentication (Required in Production)

- **Startup fails closed** if `INFERENCE_API_KEY` is missing (unless `SAYSO_ALLOW_INSECURE_LOCAL_TEST=1` is set strictly for isolated local unit tests).
- All endpoints (`/transcribe`, `/synthesize`, `/health`) require `INFERENCE_API_KEY`, verified with constant-time `hmac.compare_digest`.
- Set Space visibility to **Private** and configure the Phase 2 FastAPI client on Render with:
  - `HF_TOKEN`: a fine-grained Hugging Face **READ** token (accessing the private Space)
  - `INFERENCE_API_KEY`: matching the Space Secret
- Never expose `HF_TOKEN` or `INFERENCE_API_KEY` in frontend code, Vite env vars (`VITE_*`), logs, or Git.

## API Endpoints

| Endpoint (`api_name`) | Inputs | Output | Compute |
| :--- | :--- | :--- | :--- |
| `/transcribe` | `(audio_file, api_key)` | JSON `{ text, language, language_probability, duration, segments, elapsed_seconds }` | CPU only |
| `/synthesize` | `(text, speaker, language, instruct, api_key)` | `(wav_filepath, metadata_json)` | ZeroGPU (`@spaces.GPU`) |
| `/health` | `(api_key)` | Non-sensitive readiness JSON (no host RAM/paths/secrets/tracebacks) | CPU only |

### Supported Speakers
`aiden`, `dylan`, `eric`, `ono_anna`, `ryan` (default), `serena`, `sohee`, `uncle_fu`, `vivian`

## Deployment Steps (₹0 Free Tier)

1. Confirm your Hugging Face account has a **verified email** and is **older than 30 days**.
2. Create a new Space at `https://huggingface.co/new-space`:
   - **Name:** `sayso-inference`
   - **SDK:** `Gradio`
   - **Hardware:** `ZeroGPU` (free)
   - **Visibility:** `Private`
3. Open **Space Settings → Variables and secrets** and add:
   - Secret `INFERENCE_API_KEY`: strong random secret (required — Space will refuse to start without it).
   - Optional Variable `ZEROGPU_TTS_DURATION`: default `25` seconds (adjust after measuring live ZeroGPU latency).
   - Optional Variable `WHISPER_MODEL_SIZE`: default `small`.
   - Optional Variable `MAX_AUDIO_BYTES`: default `15728640` (15 MB).
   - Optional Variable `TEMP_WAV_TTL_SECONDS`: default `300` seconds.
4. Push the contents of `hf_space/` (excluding `tests/`) to the Space repo.
5. Verify `/health`, `/transcribe`, and `/synthesize` (all 9 speakers) on the live Space and record actual GPU execution times and quota consumption.

## ZeroGPU Quota & Compatibility Notes

- **Quota caveat:** Do not assume `ZEROGPU_TTS_DURATION` equals actual quota consumed on every request — ZeroGPU tracks allocation/reservation rules server-side and exact consumption must be verified on your live Space.
- **Dependency pins:** Aligned with Python `3.12`, `gradio==5.29.0`, `torch==2.8.0`, `torchaudio==2.8.0`, `transformers==4.57.3`, `accelerate==1.12.0`, `qwen-tts==0.1.1`, `faster-whisper==1.2.1`, and `onnxruntime>=1.20.0,<2`, with `packages.txt` (`sox`, `ffmpeg`).
- `torch.compile` and `flash-attn` are intentionally omitted because ZeroGPU lacks `nvcc` and uses pickle-based worker isolation.
- Temporary WAV files are written to a managed temp directory and automatically pruned after `TEMP_WAV_TTL_SECONDS` or when count exceeds `MAX_TEMP_WAVS`.
