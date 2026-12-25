"""Application configuration loaded from environment variables.

Values come from (highest priority first):
1. Real environment variables, e.g. ``APP_DATABASE_URL``.
2. The ``.env`` file in the repository root (copy ``.env.example`` to create it), or
   the file named by ``APP_ENV_FILE`` (the desktop app uses ``settings.env`` in its
   per-user data folder, #54).
3. The defaults below.

Relative paths (in ``APP_DATABASE_URL`` and ``APP_STORAGE_DIR``) are resolved
against the repository root, so the backend finds the same ``data/`` folder no
matter which directory you start it from.
"""

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

APP_NAME = "Untitled Uni Tutor"
APP_VERSION = "1.2.0"

# backend/app/core/config.py -> parents[3] is the repository root. In the packaged
# desktop backend (#54) the bundle folder plays that role: it holds backend/alembic.
# The desktop launcher always passes absolute data paths, so nothing relative is
# ever resolved into the installation folder.
if getattr(sys, "frozen", False):
    REPO_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)).resolve()
else:
    REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
ENV_FILE = Path(os.environ.get("APP_ENV_FILE") or REPO_ROOT / ".env")

MIB = 1024 * 1024
# File size limits (docs/specs/file-ingestion.md section 5, decision D6).
DEFAULT_UPLOAD_MAX_BYTES = 50 * MIB
DEFAULT_COURSE_RESOURCE_MAX_BYTES = 200 * MIB
# Upper bound for either setting, so a typo cannot disable the limit in practice.
MAX_CONFIGURABLE_FILE_BYTES = 10 * 1024 * MIB


AIProviderName = Literal["none", "fake", "anthropic", "openai"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        env_prefix="APP_",
        extra="ignore",
    )

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./data/app.db"
    storage_dir: Path = Path("./data/storage")
    # Largest file accepted per upload / per imported course resource, in bytes.
    upload_max_bytes: int = Field(
        default=DEFAULT_UPLOAD_MAX_BYTES, gt=0, le=MAX_CONFIGURABLE_FILE_BYTES
    )
    course_resource_max_bytes: int = Field(
        default=DEFAULT_COURSE_RESOURCE_MAX_BYTES, gt=0, le=MAX_CONFIGURABLE_FILE_BYTES
    )
    # Scratch space for parser jobs (data/tmp/parse/<job>); swept at startup.
    work_dir: Path = Path("./data/tmp")

    # Document extraction limits (docs/specs/file-ingestion.md sections 7 and 8).
    # All are checked before the expensive step they protect.
    extraction_timeout_seconds: int = Field(default=120, gt=0, le=3600)
    # Address-space cap for the parser process (Linux/macOS only; ignored on Windows).
    extraction_memory_limit_mb: int = Field(default=2048, ge=256, le=65536)
    extraction_max_chars: int = Field(default=5_000_000, gt=0, le=100_000_000)
    pdf_max_pages: int = Field(default=1000, gt=0, le=100_000)
    docx_max_entries: int = Field(default=1000, gt=0, le=100_000)
    docx_max_uncompressed_bytes: int = Field(
        default=100 * MIB, gt=0, le=MAX_CONFIGURABLE_FILE_BYTES
    )
    docx_max_compression_ratio: int = Field(default=100, gt=0, le=10_000)
    html_max_bytes: int = Field(default=10 * MIB, gt=0, le=MAX_CONFIGURABLE_FILE_BYTES)
    html_max_elements: int = Field(default=200_000, gt=0, le=10_000_000)
    html_max_depth: int = Field(default=512, gt=0, le=10_000)
    text_max_line_chars: int = Field(default=100_000, gt=0, le=10_000_000)

    bind_host: Literal["127.0.0.1", "::1"] = "127.0.0.1"
    bind_port: int = Field(default=8000, ge=1, le=65535)

    @field_validator("cors_origins")
    @classmethod
    def _local_origins(cls, value: str) -> str:
        for origin in (part.strip() for part in value.split(",") if part.strip()):
            try:
                parsed = urlsplit(origin)
                port = parsed.port
                host = parsed.hostname
                authority = f"[{host}]" if host == "::1" else host
                expected = f"http://{authority}" + (f":{port}" if port is not None else "")
                if host not in {"localhost", "127.0.0.1", "::1"} or origin != expected or port == 0:
                    raise ValueError("not a canonical local origin")
            except ValueError as exc:
                raise ValueError("APP_CORS_ORIGINS requires explicit local HTTP origins") from exc
        return value

    # Comma-separated list of browser origins allowed to call the API.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Course importer (docs/specs/ocw-importer.md). Politeness can only be made slower.
    cache_dir: Path = Path("./data/cache")
    import_request_interval_seconds: float = Field(default=1.0, ge=1.0, le=60.0)
    import_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    import_file_total_seconds: float = Field(default=600.0, gt=0, le=3600)
    import_max_bytes_per_import: int = Field(
        default=2 * 1024 * MIB, gt=0, le=MAX_CONFIGURABLE_FILE_BYTES * 10
    )
    import_metadata_max_bytes: int = Field(default=20 * MIB, gt=0, le=1024 * MIB)

    # AI providers (docs/specs/ai-integrations.md, D-016; setup in docs/AI.md).
    # No provider is used until one is chosen here. External providers also need
    # APP_AI_ALLOW_EXTERNAL=true (D-016 A3: external AI is off by default). Keys are
    # read from the environment or the git-ignored .env only; they are never stored
    # in SQLite, returned by the API or logged. Model IDs are configuration, not code.
    ai_provider: AIProviderName = "none"
    ai_allow_external: bool = False
    ai_anthropic_api_key: SecretStr | None = None
    ai_anthropic_model: str | None = Field(default=None, min_length=1, max_length=200)
    ai_openai_api_key: SecretStr | None = None
    ai_openai_model: str | None = Field(default=None, min_length=1, max_length=200)
    ai_fake_model: str = Field(default="fake-model", min_length=1, max_length=200)
    ai_max_output_tokens: int = Field(default=4096, gt=0, le=64_000)
    ai_timeout_seconds: float = Field(default=60.0, gt=0, le=900)
    # Total attempts are 1 + this; the official SDKs back off between attempts.
    ai_max_retries: int = Field(default=2, ge=0, le=5)
    # Per-task profiles (docs/AI.md). Each value is optional: an unset value uses the
    # global setting above (provider, that provider's model, output limit, timeout).
    # A task's provider may be "none" to switch AI off for that task only.
    ai_course_summary_provider: AIProviderName | None = None
    ai_course_summary_model: str | None = Field(default=None, min_length=1, max_length=200)
    ai_course_summary_max_output_tokens: int | None = Field(default=None, gt=0, le=64_000)
    ai_course_summary_timeout_seconds: float | None = Field(default=None, gt=0, le=900)
    ai_course_qa_provider: AIProviderName | None = None
    ai_course_qa_model: str | None = Field(default=None, min_length=1, max_length=200)
    ai_course_qa_max_output_tokens: int | None = Field(default=None, gt=0, le=64_000)
    ai_course_qa_timeout_seconds: float | None = Field(default=None, gt=0, le=900)
    ai_assignment_evaluation_provider: AIProviderName | None = None
    ai_assignment_evaluation_model: str | None = Field(default=None, min_length=1, max_length=200)
    ai_assignment_evaluation_max_output_tokens: int | None = Field(default=None, gt=0, le=64_000)
    ai_assignment_evaluation_timeout_seconds: float | None = Field(default=None, gt=0, le=900)
    ai_explanation_provider: AIProviderName | None = None
    ai_explanation_model: str | None = Field(default=None, min_length=1, max_length=200)
    ai_explanation_max_output_tokens: int | None = Field(default=None, gt=0, le=64_000)
    ai_explanation_timeout_seconds: float | None = Field(default=None, gt=0, le=900)
    # Optional JSON price table you maintain (docs/AI.md#cost-estimates). Without it,
    # or for a model it does not list, costs are recorded as unknown, never as zero.
    ai_price_table_file: Path | None = None

    # Folder of the static frontend export (``NEXT_OUTPUT=export``). When set, the
    # backend serves the app on its own origin instead of the landing page; the
    # desktop app uses this (#54). Unset for browser development.
    frontend_dir: Path | None = None

    @field_validator("ai_anthropic_api_key", "ai_openai_api_key", mode="before")
    @classmethod
    def _blank_key_is_unset(cls, value: object) -> object:
        # "APP_AI_OPENAI_API_KEY=" in .env means "not set", not an empty key.
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator(
        "ai_anthropic_model",
        "ai_openai_model",
        "ai_price_table_file",
        *(
            f"ai_{task}_{name}"
            for task in ("course_summary", "course_qa", "assignment_evaluation", "explanation")
            for name in ("provider", "model", "max_output_tokens", "timeout_seconds")
        ),
        mode="before",
    )
    @classmethod
    def _blank_model_is_unset(cls, value: object) -> object:
        # An empty "APP_AI_COURSE_QA_MODEL=" line in .env means "use the default".
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("database_url")
    @classmethod
    def _require_sqlite(cls, value: str) -> str:
        if not make_url(value).drivername.startswith("sqlite"):
            raise ValueError("APP_DATABASE_URL must be a SQLite URL, e.g. sqlite:///./data/app.db")
        return value

    @property
    def resolved_database_url(self) -> str:
        """The database URL with any relative file path made absolute."""
        url = make_url(self.database_url)
        database = url.database
        if not database or database == ":memory:" or Path(database).is_absolute():
            return url.render_as_string(hide_password=False)
        absolute = (REPO_ROOT / database).resolve()
        return url.set(database=str(absolute)).render_as_string(hide_password=False)

    @property
    def resolved_storage_dir(self) -> Path:
        if self.storage_dir.is_absolute():
            return self.storage_dir
        return (REPO_ROOT / self.storage_dir).resolve()

    @property
    def resolved_cache_dir(self) -> Path:
        if self.cache_dir.is_absolute():
            return self.cache_dir
        return (REPO_ROOT / self.cache_dir).resolve()

    @property
    def resolved_work_dir(self) -> Path:
        if self.work_dir.is_absolute():
            return self.work_dir
        return (REPO_ROOT / self.work_dir).resolve()

    @property
    def resolved_ai_price_table_file(self) -> Path | None:
        if self.ai_price_table_file is None or self.ai_price_table_file.is_absolute():
            return self.ai_price_table_file
        return (REPO_ROOT / self.ai_price_table_file).resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the settings, read once and reused for the app's lifetime."""
    return Settings()
