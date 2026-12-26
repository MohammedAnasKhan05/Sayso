# Sayso

**Say it. We'll help you follow through.**

**Live Demo:** [https://sayso-frontend-frem.onrender.com/](https://sayso-frontend-frem.onrender.com/)

Sayso is a voice-first AI commitment assistant that turns natural spoken conversations into tracked commitments, deadlines, and follow-ups. It transcribes speech with **Faster-Whisper**, extracts structured commitments and resolves relative dates with **Gemini**, confirms explicitly before saving, isolates each user's data behind **JWT authentication**, persists structured commitments in **PostgreSQL (Aiven)** (or **SQLite** locally), stores conversation logs and session context in **MongoDB Atlas**, and speaks back with real WAV audio from **Qwen3-TTS-12Hz-1.7B-CustomVoice**.

---

## Production Architecture (₹0/month Free Tier)

```mermaid
flowchart LR
    U[User Browser] -->|HTTPS| FE["Render Static Site<br/>React + Vite + Tailwind"]
    FE -->|REST /api/*| BE["Render Free Web Service<br/>Docker · FastAPI (Slim Image)"]

    BE -->|SQLAlchemy + Alembic<br/>SSL, pool_size=3| PG[("Aiven PostgreSQL Free<br/>commitments & conversations")]
    BE -->|PyMongo Async| MDB[("MongoDB Atlas M0 Free<br/>conversations & agent_context")]
    BE -->|HTTPS API| GEM["Gemini API<br/>(gemini-3.5-flash-lite)"]
    BE -->|"X-HF-Authorization + INFERENCE_API_KEY"| HF["Hugging Face ZeroGPU Space<br/>(Gradio SDK, Private)<br/>Whisper small (CPU INT8) +<br/>Qwen3-TTS-1.7B (@spaces.GPU)"]
```

- **Local mode (`INFERENCE_MODE=local`, default):** Runs Faster-Whisper (CPU `int8`) and Qwen3-TTS (`cuda:0`, `bfloat16`, `sdpa`) locally with SQLite (`backend/promisetracker.db`) or PostgreSQL.
- **Cloud mode (`INFERENCE_MODE=remote`):** Slim Docker backend (`backend/requirements-render.txt`, zero local ML packages) delegates STT and TTS to the private Hugging Face ZeroGPU Space (`MohammedAnasKhan005/sayso-inference`).

---

## Key Features

### Voice & AI Safety
- **Two-step confirmation guard:** Commitments are **never** saved before explicit user confirmation. `conversation_service.py` enforces a server-side `presented_for_confirmation` guard — even if an LLM erroneously returns `confirmation_state="confirmed"` on the first turn or right after clarification, the database insert is blocked until the complete draft is presented and confirmed on the next turn.
- **Zero invented deadlines:** Missing or ambiguous phrases (`"soon"`, `"later"`, `"next week"`) trigger clarifying questions. Clear relative dates (`"today"`, `"tomorrow"`, `"Friday"`) resolve against a 14-day calendar injected in `APP_TIMEZONE`.
- **9 real Qwen3-TTS speakers:** `Vivian`, `Serena`, `Uncle_Fu`, `Dylan`, `Eric`, `Ryan` (default), `Aiden`, `Ono_Anna`, `Sohee` — validated on both backend and Space (no fake audio previews, no browser `SpeechSynthesis` fallback).
- **Honest error handling:** Database errors roll back without pretending success; missing keys, unreachable services, or ZeroGPU quota exhaustion return explicit error messages (no mock transcripts or mock audio).

### Editorial UI & Interactive System
- Warm editorial design (`#F4EBDD` cream, `#0D0B09` ink, `#5A4434` secondary, `#2EA334` green accent, `#EED4AC` warm surface, `#B9A78D` borders) with `Unbounded` display typography and `Manrope` body copy.
- Eight reusable interactive primitives in `frontend/src/components/ui/`:
  - **Toggle squash** (`ToggleSquash.tsx`) — Settings toggles
  - **Hold to confirm** (`HoldToConfirmButton.tsx`) — Destructive delete modal (mouse, touch, keyboard + accessible two-step click alternative)
  - **Magnetic button** (`MagneticButton.tsx`) — Primary CTAs & voice mic (auto-disabled on touch and reduced motion)
  - **Tab pill glide** (`TabPillGlide.tsx`) — Top navigation & commitment status filters
  - **Skeleton handoff** (`SkeletonHandoff.tsx`) — Initial loading transition
  - **Button to progress** (`ProgressButton.tsx`) — Real async API feedback on Save, Done/Reopen, Confirm, and Refresh
  - **Origin-aware menu** (`OriginMenu.tsx`) — Speaker selector, priority filter, and row action menus
  - **Search expand** (`SearchExpand.tsx`) — Expanding live search across real commitments and conversations

---

## Project Structure

```text
.
├── render.yaml                  # Render Blueprint (Docker backend + Static Site frontend)
├── .env.example                 # Environment variable template (never commit .env)
├── backend/
│   ├── Dockerfile               # Lightweight Python 3.11 production image (no ML weights)
│   ├── .dockerignore
│   ├── requirements.txt         # Full local dev dependencies (Whisper + Qwen3-TTS + CUDA)
│   ├── requirements-render.txt  # Slim production dependencies (Render Free 512 MB RAM)
│   ├── alembic.ini
│   ├── alembic/                 # Database migrations (0001_initial_schema, 0002_add_users_and_isolation)
│   ├── scripts/
│   │   └── migrate_sqlite_to_postgres.py  # Idempotent SQLite -> PostgreSQL migration script
│   ├── app/
│   │   ├── main.py              # FastAPI app, lifespan, CORS, router wiring
│   │   ├── config.py            # Environment settings, DB URL/SSL normalization, auth & HF config
│   │   ├── database.py          # SQLAlchemy engine (SQLite WAL / PostgreSQL SSL + pooling)
│   │   ├── models.py            # users, commitments & conversations ORM tables
│   │   ├── schemas.py           # Pydantic REST, auth & Gemini structured output schemas
│   │   ├── routers/             # health, auth, voice, conversation, commitments
│   │   └── services/
│   │       ├── auth_service.py          # scrypt password hashing + HS256 JWT auth
│   │       ├── hf_inference_service.py  # Remote Gradio ZeroGPU HTTP client
│   │       ├── speech_service.py        # Local faster-whisper singleton
│   │       ├── tts_service.py           # Local Qwen3-TTS singleton
│   │       ├── reasoning_service.py     # Gemini structured JSON reasoning + transient retries
│   │       ├── mongodb_service.py       # Async PyMongo Atlas client (conversations & context)
│   │       ├── commitment_service.py    # User-scoped CRUD + rollback safety
│   │       └── conversation_service.py  # Orchestration + confirmation guards
│   └── tests/                   # 29 pytest unit, auth isolation & contract tests
├── frontend/
│   ├── package.json
│   ├── vite.config.ts           # Dev proxy (/api -> 127.0.0.1:8000, 120s timeout)
│   └── src/
│       ├── App.tsx
│       ├── lib/                 # api.ts, audio.ts, formatters.ts
│       ├── types/
│       └── components/          # Views, modals, waveform & ui/ primitives
└── hf_space/                    # Standalone Hugging Face ZeroGPU Gradio Space
    ├── app.py
    ├── requirements.txt         # Pinned ZeroGPU stack (torch 2.8.0, qwen-tts, av<19)
    ├── packages.txt             # sox, ffmpeg
    ├── README.md                # Space setup instructions
    └── tests/test_hf_space.py   # 9 GPU-independent Space unit tests
```

---

## API Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Status for DB (PostgreSQL/SQLite), MongoDB Atlas, Gemini, Whisper, and Qwen3-TTS |
| `POST` | `/api/auth/register` | Create a user account and return a bearer JWT |
| `POST` | `/api/auth/login` | Authenticate user credentials and return a bearer JWT |
| `GET` | `/api/auth/me` | Return the currently authenticated user profile |
| `POST` | `/api/voice/transcribe` | Audio upload → Faster-Whisper transcript (auth required; local or remote HF Space) |
| `POST` | `/api/conversation` | Gemini structured reasoning + guarded DB execution + MongoDB logging (auth required) |
| `GET` | `/api/conversations` | Signed-in user's conversation history (newest first; auth required) |
| `POST` | `/api/voice/speak` | Qwen3-TTS synthesis → `audio/wav` (auth required; supports all 9 speakers) |
| `GET` | `/api/commitments` | List signed-in user's commitments (`?status=`, `?priority=`, `?search=`) |
| `GET` | `/api/commitments/{id}` | Fetch a single owned commitment |
| `PATCH` | `/api/commitments/{id}` | Update owned commitment fields |
| `DELETE` | `/api/commitments/{id}` | Permanently delete an owned commitment |
| `POST` | `/api/commitments/{id}/complete` | Mark an owned commitment as completed |

---

## Local Development Setup

### 1. Configure `.env`
```powershell
Copy-Item .env.example .env
```
Fill in your keys (never commit `.env`):
- `GEMINI_API_KEY` and `GEMINI_MODEL=gemini-3.5-flash-lite`
- `MONGODB_URI` (or `MONGODB_USERNAME` / `MONGODB_PASSWORD` / `MONGODB_CLUSTER`)
- `DATABASE_URL` — leave commented for local SQLite (`backend/promisetracker.db`), or set your Aiven PostgreSQL URI
- For cloud voice inference (no local GPU needed): set `INFERENCE_MODE=remote`, `HF_TOKEN`, and `INFERENCE_API_KEY`

### 2. Backend Setup (Python 3.11)
```powershell
uv venv --python 3.11 backend\.venv

# Local GPU mode only (skip if using INFERENCE_MODE=remote):
uv pip install --python backend\.venv\Scripts\python.exe torch torchaudio --index-url https://download.pytorch.org/whl/cu124
uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements.txt

# Slim remote-only mode (no local ML models):
# uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements-render.txt
```

Start the backend:
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### 3. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173**.

---

## Cloud Deployment (Render Blueprint)

1. Push this repository to GitHub (verify `.env`, `*.db*`, and `backend/backups/` are excluded).
2. In **Render Dashboard → New → Blueprint**, select this repository (`render.yaml`).
3. Configure these secrets on **`sayso-backend`** (`sync: false`):
   - `AUTH_SECRET_KEY` (long random string so JWT sessions survive restarts)
   - `HF_TOKEN` (fine-grained Hugging Face **READ** token)
   - `INFERENCE_API_KEY` (matching your HF Space Secret)
   - `GEMINI_API_KEY`
   - `MONGODB_URI`
   - `DATABASE_URL` (Aiven PostgreSQL URI with SSL)
   - `CORS_ORIGINS` (exact Render Static Site URL, `https://sayso-frontend-frem.onrender.com`, no trailing slash)
4. Ensure **MongoDB Atlas → Network Access** allows Render's dynamic outbound IPs (`0.0.0.0/0` with strong auth & TLS).
5. Database schema migrations are managed explicitly via Alembic:
   ```powershell
   cd backend
   .\.venv\Scripts\alembic.exe upgrade head
   ```

---

## Running Tests & Builds

```powershell
# Backend tests (29 tests)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Hugging Face Space unit tests (9 GPU-independent tests)
cd ..
backend\.venv\Scripts\python.exe -m pytest hf_space\tests\test_hf_space.py -v

# Frontend production build
npm run build --prefix frontend
```

---

## Free-Tier Limitations

- **Render Free backend:** 512 MB RAM; spins down after 15 minutes of inactivity (~30–60s wake-up latency).
- **Hugging Face ZeroGPU Space:** Free authenticated accounts have a daily shared GPU quota (~3.5–5 min/day, resets 24h after first use). Whisper runs strictly on CPU (`0s` GPU quota); only Qwen3-TTS requests ZeroGPU allocation.
- **Aiven PostgreSQL Free:** 1 GB RAM, 1 GB disk, max 20 connections (SQLAlchemy configured with `pool_size=3, max_overflow=2, pool_pre_ping=True, pool_recycle=300`, `sslmode=require`).
- **MongoDB Atlas M0 Free:** 512 MB storage, 500 connections, pauses after 30 days of inactivity.
- **Multi-user auth scope:** Accounts are isolated with email/password registration and HS256 JWTs; email verification and password reset flows are not included yet.
