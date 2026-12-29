import logging
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
REPOS_YAML = BASE_DIR / "repos.yaml"
DEFAULT_SALT = "local-dev-salt"
MIN_ADMIN_KEY_LENGTH = 32


def _env(name: str, default: str = "") -> str:
    return os.getenv(name) or default


def _version() -> str:
    if sha := os.getenv("GIT_SHA"):
        return sha
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=BASE_DIR, capture_output=True, text=True, timeout=5
        )
        return out.stdout.strip() or "dev"
    except (OSError, subprocess.SubprocessError):
        return "dev"


def _top_k(default: int) -> int:
    raw = os.getenv("RETRIEVAL_TOP_K")
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if not 1 <= value <= 20:
        raise ValueError(f"RETRIEVAL_TOP_K must be an integer from 1 to 20, got {raw!r}")
    return value


def _origins(raw: str) -> list[str]:
    """A browser sends an origin as scheme://host[:port] with no slash at the end, so that is what is kept."""
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip().rstrip("/")]


def _load_yaml() -> dict:
    with open(BASE_DIR / "config.yaml") as f:
        return yaml.safe_load(f)


@dataclass
class Settings:
    embed_model: str
    chunk_size: int
    chunk_overlap: int
    collection: str
    top_k: int
    direct_models: dict[str, str]
    max_tokens: int
    max_tokens_voice: int
    temperature: float
    temperature_voice: float
    top_p: float
    history_limit: int
    history_budget_chars: int
    cal_base_url: str

    gateway_url: str = field(default_factory=lambda: os.getenv("GATEWAY_URL", "http://localhost:8100/v1").strip())
    gateway_key: str = field(default_factory=lambda: _env("GATEWAY_KEY"))
    gateway_connect_timeout_s: float = field(default_factory=lambda: float(_env("GATEWAY_CONNECT_TIMEOUT_S", "3")))
    gateway_first_token_timeout_s: float = field(
        default_factory=lambda: float(_env("GATEWAY_FIRST_TOKEN_TIMEOUT_S", "30"))
    )
    direct_llm_url: str = field(default_factory=lambda: _env("DIRECT_LLM_URL", "https://router.huggingface.co/v1"))
    hf_token: str = field(default_factory=lambda: _env("HF_TOKEN"))
    fallback_max_per_minute: int = field(default_factory=lambda: int(_env("FALLBACK_MAX_PER_MINUTE", "20")))
    model_busy_retry_after_s: int = field(default_factory=lambda: int(_env("MODEL_BUSY_RETRY_AFTER_S", "20")))
    voice_turn_deadline_s: float = field(default_factory=lambda: float(_env("VOICE_TURN_DEADLINE_S", "20")))
    visitor_id_salt: str = field(default_factory=lambda: _env("VISITOR_ID_SALT", DEFAULT_SALT))
    trust_proxy: bool = field(default_factory=lambda: _env("TRUST_PROXY", "false").lower() == "true")
    vapi_secret: str = field(default_factory=lambda: _env("VAPI_SECRET"))
    voice_number: str = field(default_factory=lambda: _env("VOICE_NUMBER"))
    # A public dashboard. The metrics page links to it only when this is set.
    live_metrics_url: str = field(default_factory=lambda: _env("LIVE_METRICS_URL"))
    port: int = field(default_factory=lambda: int(_env("PORT", "8200")))
    cal_api_key: str = field(default_factory=lambda: _env("CAL_API_KEY"))
    cal_event_type_id: str = field(default_factory=lambda: _env("CAL_EVENT_TYPE_ID"))
    qdrant_url: str = field(default_factory=lambda: _env("QDRANT_URL", "http://localhost:6335"))
    qdrant_api_key: str = field(default_factory=lambda: _env("QDRANT_API_KEY"))
    database_url: str = field(
        default_factory=lambda: _env("DATABASE_URL", "postgresql://diablo:diablo@localhost:5434/diablo")
    )
    github_token: str = field(default_factory=lambda: _env("GITHUB_TOKEN"))
    # The owner's public identities for the live tools. They come from here, never from a visitor.
    github_owner: str = field(default_factory=lambda: _env("GITHUB_OWNER", "Raghavendra1729-cell"))
    codeforces_handle: str = field(default_factory=lambda: _env("CODEFORCES_HANDLE", "Raghav1729420"))
    leetcode_handle: str = field(default_factory=lambda: _env("LEETCODE_HANDLE", "Raghavendra-1729-cell"))
    atcoder_handle: str = field(default_factory=lambda: _env("ATCODER_HANDLE", "Raghav1729"))
    codechef_handle: str = field(default_factory=lambda: _env("CODECHEF_HANDLE", "raghav1729420"))
    # Once an hour the worker looks for new repos and for pushes it has no webhook for: GitHub allows 60
    # unauthenticated calls an hour and a new repo does not need to be searchable within minutes.
    repo_discovery_every_s: int = field(default_factory=lambda: int(_env("REPO_DISCOVERY_EVERY_S", "3600")))
    # He has older public repos he chose not to index, so only repos created after this are added by themselves.
    discover_repos_since: str = field(default_factory=lambda: _env("DISCOVER_REPOS_SINCE", "2026-12-17T00:00:00+00:00"))
    github_webhook_secret: str = field(default_factory=lambda: _env("GITHUB_WEBHOOK_SECRET"))
    admin_key: str = field(default_factory=lambda: _env("ADMIN_KEY"))
    metrics_token: str = field(default_factory=lambda: _env("METRICS_TOKEN"))
    worker_enabled: bool = field(default_factory=lambda: _env("WORKER_ENABLED", "true").lower() != "false")
    worker_poll_s: float = field(default_factory=lambda: float(_env("WORKER_POLL_S", "5")))
    index_max_attempts: int = field(default_factory=lambda: int(_env("INDEX_MAX_ATTEMPTS", "5")))
    git_sha: str = field(default_factory=_version)
    # docker-compose.prod.yml sets it. A laptop and the tests leave it unset.
    production: bool = field(default_factory=lambda: _env("DIABLO_ENV").strip().lower() == "production")
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))
    allowed_origins: list[str] = field(default_factory=lambda: _origins(_env("ALLOWED_ORIGINS")))

    @property
    def booking_enabled(self) -> bool:
        return bool(self.cal_api_key) and self.cal_event_type_id.isdigit()

    @property
    def admin_enabled(self) -> bool:
        return len(self.admin_key) >= MIN_ADMIN_KEY_LENGTH

    @property
    def metrics_token_enabled(self) -> bool:
        return len(self.metrics_token) >= MIN_ADMIN_KEY_LENGTH


def load_settings() -> Settings:
    y = _load_yaml()
    llm = y["llm"]
    return Settings(
        embed_model=y["embedding"]["model"],
        chunk_size=y["chunking"]["chunk_size"],
        chunk_overlap=y["chunking"]["overlap"],
        collection=_env("QDRANT_COLLECTION", y["vectordb"]["collection"]),
        top_k=_top_k(y["retrieval"]["top_k"]),
        direct_models=dict(llm["direct_models"]),
        max_tokens=llm["max_tokens"],
        max_tokens_voice=llm["max_tokens_voice"],
        temperature=llm["temperature"],
        temperature_voice=llm["temperature_voice"],
        top_p=llm["top_p"],
        history_limit=llm["history_limit"],
        history_budget_chars=(llm["context_tokens"] - llm["max_tokens"] - llm["prompt_reserve_tokens"])
        * llm["chars_per_token"],
        cal_base_url=y["calendar"]["calcom_base_url"],
    )


settings = load_settings()


def validate_env() -> None:
    """Only logs which optional features are off; it never raises."""
    if not settings.cal_api_key:
        logger.warning("CAL_API_KEY is not set: booking is off")
    elif not settings.booking_enabled:
        logger.warning("CAL_EVENT_TYPE_ID is not a number: booking is off")
    if not settings.gateway_url:
        logger.warning("GATEWAY_URL is empty: every model call goes to the direct provider")
    if not settings.hf_token:
        logger.warning("HF_TOKEN is not set: no direct model fallback when the gateway is down")
    if not settings.gateway_key:
        logger.warning("GATEWAY_KEY is not set: gateway calls go out without a key")
    if not settings.github_webhook_secret:
        logger.warning("GITHUB_WEBHOOK_SECRET is not set: GitHub webhooks are off")
    if not settings.admin_key:
        logger.warning("ADMIN_KEY is not set: admin endpoints are off")
    elif not settings.admin_enabled:
        logger.warning("ADMIN_KEY is shorter than %d characters: admin endpoints are off", MIN_ADMIN_KEY_LENGTH)
    if settings.metrics_token and not settings.metrics_token_enabled:
        logger.warning("METRICS_TOKEN is shorter than %d characters: it is ignored", MIN_ADMIN_KEY_LENGTH)
    if settings.visitor_id_salt == DEFAULT_SALT and settings.git_sha != "dev":
        logger.warning("VISITOR_ID_SALT is the default value; set your own")
