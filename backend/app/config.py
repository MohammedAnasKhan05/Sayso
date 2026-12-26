"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List, Literal
from urllib.parse import quote_plus, unquote

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # App
    app_name: str = "PromiseTracker"
    app_timezone: str = Field(
        default="Asia/Kolkata",
        validation_alias=AliasChoices("APP_TIMEZONE", "TIMEZONE"),
    )
    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'promisetracker.db').as_posix()}"
    database_ssl_mode: str = Field(
        default="require",
        validation_alias=AliasChoices("DATABASE_SSL_MODE", "DB_SSL_MODE"),
    )
    database_pool_size: int = 3
    database_max_overflow: int = 2
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Authentication (per-user data isolation)
    auth_secret_key: str = ""
    auth_token_expire_hours: int = 168  # 7 days

    # MongoDB Atlas (conversations & agent_context)
    mongodb_uri: str = ""
    mongodb_username: str = ""
    mongodb_password: str = ""
    mongodb_cluster: str = ""
    mongodb_db_name: str = "promisetracker"

    # Gemini Reasoning
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Inference Routing ("local" uses on-machine models; "remote" calls HF ZeroGPU Space)
    inference_mode: Literal["local", "remote"] = "local"
    hf_space_id: str = "MohammedAnasKhan005/sayso-inference"
    hf_space_url: str = "https://mohammedanaskhan005-sayso-inference.hf.space"
    hf_token: str = ""
    inference_api_key: str = ""
    hf_request_timeout_seconds: float = 120.0
    hf_health_timeout_seconds: float = 15.0

    # faster-whisper STT (local mode)
    whisper_model_size: str = Field(
        default="small",
        validation_alias=AliasChoices("WHISPER_MODEL_SIZE", "MODEL_SIZE"),
    )
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_preload_on_startup: bool = False

    # Qwen3-TTS
    tts_model_id: str = Field(
        default="Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        validation_alias=AliasChoices("TTS_MODEL_ID", "TTS_MODEL"),
    )
    tts_device: str = Field(
        default="auto",
        validation_alias=AliasChoices("TTS_DEVICE", "DEVICE"),
    )
    tts_dtype: str = "auto"
    tts_attn_implementation: str = "auto"
    tts_speaker: str = "Ryan"
    tts_language: str = "English"
    tts_instruct: str = "Speak naturally in a calm, warm, and helpful assistant tone."
    tts_preload_on_startup: bool = False
    tts_allow_cpu_fallback: bool = False

    @property
    def resolved_database_url(self) -> str:
        """Resolve relative SQLite URLs against BACKEND_ROOT so cwd never splits databases."""
        raw_url = (self.database_url or "").strip()
        if not raw_url:
            return f"sqlite:///{(BACKEND_ROOT / 'promisetracker.db').as_posix()}"

        if raw_url.startswith("sqlite:///"):
            raw_path = raw_url[len("sqlite:///"):]
            # Leave in-memory SQLite URLs untouched
            if not raw_path or raw_path == ":memory:":
                return raw_url
            p = Path(raw_path)
            if not p.is_absolute():
                resolved = (BACKEND_ROOT / p).resolve()
                return f"sqlite:///{resolved.as_posix()}"
        elif raw_url.startswith("postgres://"):
            return "postgresql+psycopg://" + raw_url[len("postgres://"):]
        elif raw_url.startswith("postgresql://"):
            return "postgresql+psycopg://" + raw_url[len("postgresql://"):]
        return raw_url

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def use_remote_inference(self) -> bool:
        return self.inference_mode == "remote"

    @property
    def hf_configured(self) -> bool:
        return bool(
            (self.hf_space_url or "").strip()
            and (self.hf_token or "").strip()
            and (self.inference_api_key or "").strip()
        )

    @property
    def gemini_configured(self) -> bool:
        key = (self.gemini_api_key or "").strip()
        return bool(key) and key != "your_gemini_api_key_here"

    @property
    def resolved_mongodb_uri(self) -> str:
        """Return a safely URL-encoded MongoDB URI from MONGODB_URI or separate credentials."""
        raw_uri = (self.mongodb_uri or "").strip().strip('"').strip("'")
        user = (self.mongodb_username or "").strip().strip('"').strip("'")
        pwd = (self.mongodb_password or "").strip().strip('"').strip("'")
        cluster = (self.mongodb_cluster or "").strip().strip('"').strip("'")

        if raw_uri and "://" in raw_uri:
            scheme, rest = raw_uri.split("://", 1)
            if "@" in rest:
                # Split on the LAST '@' so unencoded '@' inside password is handled safely
                userinfo, hostpart = rest.rsplit("@", 1)
                if ":" in userinfo:
                    u_raw, p_raw = userinfo.split(":", 1)
                    u_enc = quote_plus(unquote(u_raw))
                    p_enc = quote_plus(unquote(p_raw))
                    return f"{scheme}://{u_enc}:{p_enc}@{hostpart}"
            elif user and pwd:
                return f"{scheme}://{quote_plus(user)}:{quote_plus(pwd)}@{rest}"
            return raw_uri

        if user and pwd and cluster:
            return (
                f"mongodb+srv://{quote_plus(user)}:{quote_plus(pwd)}@{cluster}"
                "/?retryWrites=true&w=majority"
            )
        return raw_uri

    @property
    def mongodb_configured(self) -> bool:
        uri = self.resolved_mongodb_uri
        return bool(uri) and "your_mongodb_uri" not in uri and "<password>" not in uri and "<username>" not in uri


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
