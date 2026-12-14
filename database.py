import aiosqlite

from pathlib import Path


class Database:

    def __init__(self, database_path: str):

        self.path = database_path
        self.connection = None

    async def initialize(self):

        # Cria a pasta do banco caso não exista.
        Path(self.path).parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.connection = await aiosqlite.connect(
            self.path
        )

        self.connection.row_factory = aiosqlite.Row

        await self.connection.execute(
            "PRAGMA foreign_keys = ON"
        )

        await self.connection.execute(
            "PRAGMA journal_mode = WAL"
        )

        await self.connection.executescript("""

        CREATE TABLE IF NOT EXISTS guild_settings (

            guild_id INTEGER PRIMARY KEY,

            welcome_channel_id INTEGER,

            live_alert_channel_id INTEGER,

            live_alert_role_id INTEGER,

            log_channel_id INTEGER,

            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP

        );


        CREATE TABLE IF NOT EXISTS tracked_streamers (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            guild_id INTEGER NOT NULL,

            platform TEXT NOT NULL,

            username TEXT NOT NULL,

            display_name TEXT,

            alert_channel_id INTEGER,

            alert_role_id INTEGER,

            enabled INTEGER NOT NULL DEFAULT 1,

            last_live_id TEXT,

            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            UNIQUE(guild_id, platform, username)

        );


        CREATE TABLE IF NOT EXISTS member_xp (

            guild_id INTEGER NOT NULL,

            user_id INTEGER NOT NULL,

            xp INTEGER NOT NULL DEFAULT 0,

            level INTEGER NOT NULL DEFAULT 0,

            PRIMARY KEY (guild_id, user_id)

        );


        CREATE TABLE IF NOT EXISTS game_roles (

            guild_id INTEGER NOT NULL,

            game TEXT NOT NULL,

            role_id INTEGER NOT NULL,

            PRIMARY KEY (guild_id, game)

        );


        CREATE TABLE IF NOT EXISTS temp_voice_channels (

            channel_id INTEGER PRIMARY KEY,

            guild_id INTEGER NOT NULL,

            owner_id INTEGER NOT NULL

        );


        CREATE TABLE IF NOT EXISTS quiz_scores (

            guild_id INTEGER NOT NULL,

            user_id INTEGER NOT NULL,

            score INTEGER NOT NULL DEFAULT 0,

            PRIMARY KEY (guild_id, user_id)

        );


        CREATE TABLE IF NOT EXISTS moderation_config (

            guild_id INTEGER PRIMARY KEY,

            log_channel_id INTEGER,

            link_filter INTEGER NOT NULL DEFAULT 0

        );

        """)

        await self.connection.commit()

    async def close(self):

        if self.connection is not None:

            await self.connection.close()

            self.connection = None

    async def execute(
        self,
        query: str,
        parameters: tuple = ()
    ):

        if self.connection is None:

            raise RuntimeError(
                "Banco de dados ainda não foi inicializado."
            )

        await self.connection.execute(
            query,
            parameters
        )

        await self.connection.commit()

    async def fetch_all(
        self,
        query: str,
        parameters: tuple = ()
    ):

        if self.connection is None:

            raise RuntimeError(
                "Banco de dados ainda não foi inicializado."
            )

        async with self.connection.execute(
            query,
            parameters
        ) as cursor:

            return await cursor.fetchall()

    async def fetch_one(
        self,
        query: str,
        parameters: tuple = ()
    ):

        if self.connection is None:

            raise RuntimeError(
                "Banco de dados ainda não foi inicializado."
            )

        async with self.connection.execute(
            query,
            parameters
        ) as cursor:

            return await cursor.fetchone()