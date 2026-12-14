import os

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:

    # Discord
    discord_token: str = os.getenv(
        "DISCORD_TOKEN",
        ""
    )

    test_guild_id: int = int(
        os.getenv("TEST_GUILD_ID", "0") or "0"
    )

    # Banco de dados
    database_path: str = os.getenv(
        "DATABASE_PATH",
        "data/ventura.sqlite3"
    )

    # Logs
    log_level: str = os.getenv(
        "LOG_LEVEL",
        "INFO"
    )

    # Twitch
    twitch_client_id: str = os.getenv(
        "TWITCH_CLIENT_ID",
        ""
    )

    twitch_client_secret: str = os.getenv(
        "TWITCH_CLIENT_SECRET",
        ""
    )

    # YouTube
    youtube_api_key: str = os.getenv(
        "YOUTUBE_API_KEY",
        ""
    )

    # Intervalo de verificações de lives (segundos)
    live_check_interval: int = int(
        os.getenv("LIVE_CHECK_INTERVAL", "60")
    )


settings = Settings()