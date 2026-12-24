"""Runtime configuration. Every secret comes from the environment; nothing is committed."""

from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../../.env"), extra="ignore")

    app_env: str = "local"  # local | ci | staging | production
    auto_migrate: bool = True  # upgrade the schema to the code's Alembic head on the first request (core/migrate.py)
    database_url: str = "postgresql+psycopg://grideye:grideye@localhost:5432/grideye"

    # Web origins allowed to call the API directly (the web app normally proxies).
    api_cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    session_ttl_hours: int = 12

    # --- AI -----------------------------------------------------------------
    # "auto": Anthropic when ANTHROPIC_API_KEY is set, otherwise the deterministic
    # extractive provider. "extractive" forces the offline provider.
    llm_provider: str = "auto"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"

    # --- Ingestion ------------------------------------------------------------
    ingestion_user_agent: str = "GRIDEYE-intelligence-bot/0.1 (+hackathon research prototype)"
    ingestion_timeout_seconds: float = 20.0
    # Free ENTSO-E Transparency Platform token (outages). Without it, outages are reported as not configured.
    #: Accepts ENTSOE_API_TOKEN or ENTSOE_API_KEY.
    entsoe_api_token: str | None = Field(default=None, validation_alias=AliasChoices("ENTSOE_API_TOKEN", "ENTSOE_API_KEY", "entsoe_api_token"))
    # Social listening (institutions only; no user names are stored). Reddit's official Data API (free, non-commercial):
    # create a "script" app at reddit.com/prefs/apps. X API v2 recent search needs a paid plan; Meta has no key path here yet.
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    x_bearer_token: str | None = None
    # Optional: GitHub token (fine-grained, Actions: write on this repository only) to start the PyPSA confirmation run
    # right away. Without it, queued risk scenarios run with the next scheduled simulation.
    github_dispatch_token: str | None = None
    github_repo: str = "AntoniosTroullos/Grideye"
    # Protects /internal/* cron endpoints (Vercel Cron or an external scheduler).
    cron_secret: str | None = None

    # --- Notifications ----------------------------------------------------------
    # "sandbox" never contacts a third party; deliveries are recorded as simulated.
    notification_mode: str = "sandbox"
    #: Demo replay events (data_origin = synthetic) stay out of every feed unless this is true (signal-quality-v1).
    show_synthetic_events: bool = False
    smtp_url: str | None = None
    sms_provider_url: str | None = None
    vapid_public_key: str | None = None
    vapid_private_key: str | None = None

    # The countries of the relevance score (scoring-v4). GridEye is for every European operator, so all of Europe (geo.EUROPE)
    # counts the same. An installation for one operator can set its own home and neighbour countries.
    home_countries: str = ("AL,AT,BA,BE,BG,CH,CY,CZ,DE,DK,EE,ES,FI,FR,GB,GR,HR,HU,IE,IS,IT,LT,LU,LV,MD,ME,MK,MT,NL,NO,PL,PT,RO,RS,SE,SI,SK,UA,XK")
    neighbour_countries: str = ""

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.api_cors_origins.split(",") if o.strip()]

    @property
    def home_country_set(self) -> set[str]:
        return {c.strip() for c in self.home_countries.split(",") if c.strip()}

    @property
    def neighbour_country_set(self) -> set[str]:
        return {c.strip() for c in self.neighbour_countries.split(",") if c.strip()}

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        # Neon and Vercel hand out postgres:// URLs; SQLAlchemy needs the driver.
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
