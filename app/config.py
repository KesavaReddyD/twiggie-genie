"""Application settings loaded from environment variables."""

from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_async_database_url(url: str) -> tuple[str, dict[str, str]]:
    """Convert a Postgres URL to asyncpg format and extract SSL connect_args.

    asyncpg does not accept ``sslmode`` or ``channel_binding`` query parameters
    (which Neon includes by default). They are stripped and translated into
    ``connect_args={"ssl": "require"}``.
    """
    if not url:
        return "", {}

    parsed = urlsplit(url)
    scheme = parsed.scheme
    if scheme == "postgres":
        scheme = "postgresql+asyncpg"
    elif scheme == "postgresql":
        scheme = "postgresql+asyncpg"

    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    connect_args: dict[str, str] = {}
    filtered_pairs: list[tuple[str, str]] = []

    for key, value in query_pairs:
        lower = key.lower()
        if lower == "sslmode":
            if value.lower() not in ("disable", "allow"):
                connect_args["ssl"] = "require"
        elif lower == "channel_binding":
            # asyncpg handles this natively or ignores it; query param causes TypeError
            continue
        else:
            filtered_pairs.append((key, value))

    clean_url = urlunsplit(
        (scheme, parsed.netloc, parsed.path, urlencode(filtered_pairs), parsed.fragment)
    )
    return clean_url, connect_args


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = ""
    test_database_url: str = ""

    llm_api_key: str = ""
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_model: str = "gemini-3.5-flash-lite"

    app_base_url: str = "http://localhost:8000"
    mcp_internal_url: str = ""

    sim_time_scale: float = 10.0
    eval_token_enabled: bool = True
    confirmation_ttl_seconds: int = 600
    session_ttl_days: int = 7
    port: int = 8000

    @property
    def effective_mcp_internal_url(self) -> str:
        return self.mcp_internal_url or f"http://127.0.0.1:{self.port}/mcp"


@lru_cache
def get_settings() -> Settings:
    return Settings()
