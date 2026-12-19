"""Application settings. Every name here is a variable from spec section 6 (.env.example),
plus DATA_DIR (docs/DECISIONS.md #2). Thresholds are never inlined elsewhere: read them from here."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", ".env"), env_file_encoding="utf-8", extra="ignore")

    # --- database ---
    DATABASE_URL: str = "postgresql+psycopg://nivaran:nivaran@db:5432/nivaran"
    DATA_DIR: Path = Field(default=REPO_ROOT / "data")

    # --- LLM ---
    LLM_PROVIDER: Literal["gemini", "anthropic"] = "gemini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    ANTHROPIC_API_KEY: str = ""
    LLM_MODEL: str = "claude-opus-5-5"  # the Anthropic model
    LLM_EFFORT_DEFAULT: str = "low"
    LLM_MAX_CALLS_PER_MINUTE: int = 0  # 0 = no limit; free tiers refuse calls above theirs

    # --- speech to text ---
    STT_PROVIDER: Literal["sarvam", "whisper_local", "disabled"] = "sarvam"
    SARVAM_API_KEY: str = ""
    SARVAM_STT_MODEL: str = "saaras:v3"
    WHISPER_MODEL_SIZE: str = "small"

    # --- embeddings ---
    EMBEDDING_MODEL: str = "paraphrase-multilingual-MiniLM-L12-v2"
    EMBEDDING_DIM: int = 384

    # --- policy / agents ---
    GATE_CONFIDENCE_THRESHOLD: float = 0.80
    # How much each signal counts towards the computed confidence (docs/DECISIONS.md #103).
    CONFIDENCE_W_MODEL: float = 0.40
    CONFIDENCE_W_MARGIN: float = 0.15
    CONFIDENCE_W_NEIGHBOURS: float = 0.35
    CONFIDENCE_W_COMPLETE: float = 0.10
    RAG_TOP_K: int = 5
    DEDUP_SIMILARITY_SAME_LOCALITY: float = 0.65  # measured, docs/DECISIONS.md #49
    DEDUP_SIMILARITY_SAME_TALUKA: float = 0.90
    DEDUP_WINDOW_HOURS: int = 72  # for a complaint without a category, or a category without history
    DEDUP_WINDOW_MIN_HOURS: int = 48  # the window follows the category's usual time to fix, within these limits
    DEDUP_WINDOW_MAX_HOURS: int = 336
    RECURRENCE_WINDOW_DAYS: int = 30
    # Days after a proposed resolution before the citizen is reminded once. After twice that an officer may close it.
    CONFIRM_REMINDER_DAYS: int = 3
    # Insight (docs/DECISIONS.md #115 to #119).
    SMALL_CELL_MIN: int = 3  # a public count below this is not shown
    REPORT_UTC_OFFSET_MINUTES: int = 330  # day boundaries in charts: India Standard Time
    INSIGHTS_JOB_INTERVAL_SECONDS: int = 3600  # 0 switches the job off
    SURGE_WINDOW_HOURS: int = 72
    SURGE_MIN_COUNT: int = 5
    SURGE_P_VALUE: float = 0.01
    QUIET_PERIOD_DAYS: int = 30
    QUIET_MIN_EXPECTED: float = 5.0
    QUIET_P_VALUE: float = 0.05
    # List prices of the model in use, per million tokens. Unset: the cost meter shows tokens only.
    LLM_PRICE_INPUT_USD: float | None = None
    LLM_PRICE_OUTPUT_USD: float | None = None
    USD_INR: float | None = None
    RECURRENCE_MIN_COUNT: int = 3
    SLA_RISK_ESCALATE_AT: float = 0.80
    SLA_ESCALATE_MIN_ELAPSED: float = 0.75  # share of the SLA that must have passed, docs/DECISIONS.md #63
    SLA_JOB_INTERVAL_SECONDS: int = 60  # 0 switches the job off
    SLA_BACKLOG_WEIGHT: float = 0.10  # most that an overloaded department adds to a ticket's risk

    # --- abuse limits (per API process; 0 switches one off) ---
    RATE_LIMIT_MESSAGES_PER_MINUTE: int = 30  # per citizen
    RATE_LIMIT_TICKETS_PER_DAY: int = 30  # per citizen
    RATE_LIMIT_CITIZENS_PER_HOUR: int = 120  # per network address

    # --- observability ---
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_BASE_URL: str = "https://cloud.langfuse.com"
    LANGFUSE_TRACES_PUBLIC: bool = True

    # --- actions ---
    WEBHOOK_MODE: Literal["mock", "n8n"] = "mock"
    N8N_WEBHOOK_URL: str = ""
    PUBLIC_API_BASE_URL: str = "http://localhost:8000"
    SMTP_ENABLED: bool = False
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    NOTIFY_FROM: str = "nivaran-demo@example.invalid"

    # --- demo ---
    DEMO_MODE: bool = True
    OFFICER_API_TOKEN: str = "change-me"
    SENSITIVE_REVIEWER_TOKEN: str = ""  # officer who may reveal protected contacts; empty = nobody

    @property
    def llm_key(self) -> str:
        return self.GEMINI_API_KEY if self.LLM_PROVIDER == "gemini" else self.ANTHROPIC_API_KEY

    @property
    def llm_model(self) -> str:
        return self.GEMINI_MODEL if self.LLM_PROVIDER == "gemini" else self.LLM_MODEL

    @field_validator("OFFICER_API_TOKEN", "SENSITIVE_REVIEWER_TOKEN")
    @classmethod
    def _real_token(cls, value: str) -> str:
        """Docker Compose reads `NAME=   # comment` as the value "# comment", which would be a public password."""
        value = value.strip()
        return "" if value.startswith("#") else value


settings = Settings()
