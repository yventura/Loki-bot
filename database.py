
import asyncio
from pathlib import Path

import aiosqlite


class Database:
    def __init__(self, database_path: str):
        self.path = database_path
        self.connection = None
        self.lock = asyncio.Lock()

    async def initialize(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = await aiosqlite.connect(self.path)
        self.connection.row_factory = aiosqlite.Row

        await self.connection.execute("PRAGMA foreign_keys = ON")
        await self.connection.execute("PRAGMA journal_mode = WAL")
        # NORMAL é seguro com WAL e evita fsync a cada commit.
        await self.connection.execute("PRAGMA synchronous = NORMAL")
        # Espera até 5s por uma trava em vez de falhar na hora.
        await self.connection.execute("PRAGMA busy_timeout = 5000")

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
            level INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (guild_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS xp_message_activity (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            last_award_at REAL NOT NULL DEFAULT 0,
            daily_date TEXT NOT NULL DEFAULT '',
            daily_xp INTEGER NOT NULL DEFAULT 0,
            recent_hashes TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (guild_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS xp_channels (
            guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (guild_id, channel_id)
        );

        CREATE TABLE IF NOT EXISTS xp_quests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            quest_type TEXT NOT NULL,
            target INTEGER NOT NULL,
            reward_xp INTEGER NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            starts_at TEXT,
            ends_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS xp_quest_progress (
            quest_id INTEGER NOT NULL,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0,
            completed INTEGER NOT NULL DEFAULT 0,
            claimed INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (quest_id, user_id),
            FOREIGN KEY (quest_id) REFERENCES xp_quests(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS xp_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            source TEXT NOT NULL,
            reference_id TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS fragment_wallets (
            server_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            balance INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (server_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS fragment_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            server_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            transaction_type TEXT NOT NULL,
            description TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS guilds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            server_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            tag TEXT NOT NULL,
            description TEXT,
            leader_id INTEGER NOT NULL,
            treasury INTEGER NOT NULL DEFAULT 0,
            max_members INTEGER NOT NULL DEFAULT 10,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            is_active INTEGER NOT NULL DEFAULT 1,
            UNIQUE(server_id, name),
            UNIQUE(server_id, tag)
        );

        CREATE TABLE IF NOT EXISTS guild_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            server_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            contributed_total INTEGER NOT NULL DEFAULT 0,
            joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(server_id, user_id),
            FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS guild_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            server_id INTEGER NOT NULL,
            invited_user_id INTEGER NOT NULL,
            invited_by INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            expires_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS guild_upgrades (
            guild_id INTEGER NOT NULL,
            upgrade_key TEXT NOT NULL,
            level INTEGER NOT NULL DEFAULT 1,
            purchased_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, upgrade_key),
            FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS guild_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            actor_id INTEGER,
            amount INTEGER NOT NULL,
            transaction_type TEXT NOT NULL,
            description TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS guild_seasons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            server_id INTEGER NOT NULL,
            season_number INTEGER NOT NULL,
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            UNIQUE(server_id, season_number)
        );

        CREATE TABLE IF NOT EXISTS guild_season_scores (
            season_id INTEGER NOT NULL,
            guild_id INTEGER NOT NULL,
            points INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (season_id, guild_id),
            FOREIGN KEY (season_id) REFERENCES guild_seasons(id) ON DELETE CASCADE,
            FOREIGN KEY (guild_id) REFERENCES guilds(id) ON DELETE CASCADE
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

        CREATE TABLE IF NOT EXISTS guild_foundations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            server_id INTEGER NOT NULL,
            leader_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            tag TEXT NOT NULL,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS guild_foundation_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            foundation_id INTEGER NOT NULL,
            invited_user_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            responded_at TEXT,
            dm_channel_id INTEGER,
            dm_message_id INTEGER,
            UNIQUE(foundation_id, invited_user_id),
            FOREIGN KEY (foundation_id) REFERENCES guild_foundations(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS loki_quests (
            guild_id INTEGER NOT NULL,
            quest_key TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            period_type TEXT NOT NULL,
            quest_type TEXT NOT NULL,
            target INTEGER NOT NULL,
            reward_xp INTEGER NOT NULL DEFAULT 0,
            reward_fragments INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, quest_key)
        );

        CREATE TABLE IF NOT EXISTS loki_quest_progress (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            quest_key TEXT NOT NULL,
            period_start TEXT NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0,
            completed INTEGER NOT NULL DEFAULT 0,
            claimed INTEGER NOT NULL DEFAULT 0,
            completed_at TEXT,
            claimed_at TEXT,
            PRIMARY KEY (
                guild_id,
                user_id,
                quest_key,
                period_start
            )
        );

        CREATE TABLE IF NOT EXISTS gartic_games (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            host_id INTEGER NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'waiting',
            current_round_id INTEGER,
            round_number INTEGER NOT NULL DEFAULT 0,
            hints_used INTEGER NOT NULL DEFAULT 0,
            skips_used INTEGER NOT NULL DEFAULT 0,
            remaining_seconds INTEGER NOT NULL DEFAULT 60,
            round_started_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            finished_at TEXT
        );

        CREATE TABLE IF NOT EXISTS gartic_game_players (
            game_id INTEGER NOT NULL,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            score INTEGER NOT NULL DEFAULT 0,
            joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (game_id, user_id),
            FOREIGN KEY (game_id) REFERENCES gartic_games(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS gartic_rounds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id INTEGER NOT NULL,
            round_number INTEGER NOT NULL,
            mode TEXT NOT NULL,
            answer TEXT NOT NULL,
            drawer_id INTEGER,
            image_id INTEGER,
            status TEXT NOT NULL DEFAULT 'active',
            started_at TEXT NOT NULL,
            ended_at TEXT,
            winner_id INTEGER,
            hints_used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(game_id, round_number),
            FOREIGN KEY (game_id) REFERENCES gartic_games(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS gartic_images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER,
            title TEXT NOT NULL,
            image_url TEXT NOT NULL,
            source_type TEXT NOT NULL,
            source_name TEXT,
            source_url TEXT,
            license TEXT,
            uploaded_by INTEGER,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS gartic_words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            word TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'geral',
            difficulty TEXT NOT NULL DEFAULT 'normal',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(word)
        );

        CREATE TABLE IF NOT EXISTS gartic_used_images (
            game_id INTEGER NOT NULL,
            image_id INTEGER NOT NULL,
            used_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (game_id, image_id),
            FOREIGN KEY (game_id) REFERENCES gartic_games(id) ON DELETE CASCADE,
            FOREIGN KEY (image_id) REFERENCES gartic_images(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_guild_members_guild
            ON guild_members(guild_id);

        CREATE INDEX IF NOT EXISTS idx_guild_invites_user
            ON guild_invites(server_id, invited_user_id, status);

        CREATE INDEX IF NOT EXISTS idx_fragment_transactions_user
            ON fragment_transactions(server_id, user_id);

        CREATE INDEX IF NOT EXISTS idx_foundations_pending
            ON guild_foundations(server_id, status);

        CREATE INDEX IF NOT EXISTS idx_foundation_invites_user
            ON guild_foundation_invites(invited_user_id, status);

        CREATE INDEX IF NOT EXISTS idx_gartic_games_guild_status
            ON gartic_games(guild_id, status);

        CREATE INDEX IF NOT EXISTS idx_gartic_rounds_game
            ON gartic_rounds(game_id, round_number);

        CREATE INDEX IF NOT EXISTS idx_gartic_images_active
            ON gartic_images(active, source_type);

        CREATE INDEX IF NOT EXISTS idx_gartic_words_active
            ON gartic_words(active, category, difficulty);

        -- Preventivo: ranking (ORDER BY xp DESC LIMIT 10) sem
        -- ordenação temporária conforme a base de membros cresce.
        CREATE INDEX IF NOT EXISTS idx_member_xp_ranking
            ON member_xp(guild_id, xp DESC);
        """)

        columns_cursor = await self.connection.execute(
            "PRAGMA table_info(guild_foundation_invites)"
        )
        columns = {row["name"] for row in await columns_cursor.fetchall()}

        if "dm_channel_id" not in columns:
            await self.connection.execute(
                "ALTER TABLE guild_foundation_invites ADD COLUMN dm_channel_id INTEGER"
            )

        if "dm_message_id" not in columns:
            await self.connection.execute(
                "ALTER TABLE guild_foundation_invites ADD COLUMN dm_message_id INTEGER"
            )

        await self.connection.execute(
            "UPDATE member_xp SET level = 1 WHERE level < 1"
        )

        await self.connection.commit()

    async def close(self):
        if self.connection is not None:
            await self.connection.close()
            self.connection = None

    async def execute(self, query: str, parameters: tuple = ()):
        """Executa uma escrita e retorna ``cursor.rowcount``.

        Em erro, faz rollback antes de relançar: sem isso, um
        IntegrityError (ex.: INSERT duplicado) deixaria a transação
        aberta na conexão compartilhada. Transações multi-statement
        usam ``self.connection`` direto sob ``self.lock``, não aqui.
        """
        if self.connection is None:
            raise RuntimeError("Banco de dados ainda não foi inicializado.")

        async with self.lock:
            try:
                cursor = await self.connection.execute(query, parameters)
                await self.connection.commit()
                return cursor.rowcount
            except Exception:
                await self.connection.rollback()
                raise

    async def fetch_all(self, query: str, parameters: tuple = ()):
        if self.connection is None:
            raise RuntimeError("Banco de dados ainda não foi inicializado.")

        async with self.lock:
            async with self.connection.execute(query, parameters) as cursor:
                return await cursor.fetchall()

    async def fetch_one(self, query: str, parameters: tuple = ()):
        if self.connection is None:
            raise RuntimeError("Banco de dados ainda não foi inicializado.")

        async with self.lock:
            async with self.connection.execute(query, parameters) as cursor:
                return await cursor.fetchone()

    async def get_fragment_balance(self, server_id: int, user_id: int) -> int:
        row = await self.fetch_one(
            "SELECT balance FROM fragment_wallets WHERE server_id = ? AND user_id = ?",
            (server_id, user_id),
        )

        return row["balance"] if row else 0

    async def add_fragments(
        self,
        server_id: int,
        user_id: int,
        amount: int,
        transaction_type: str,
        description: str = ""
    ):
        if amount <= 0:
            raise ValueError("A quantidade de fragmentos deve ser positiva.")

        if self.connection is None:
            raise RuntimeError("Banco de dados ainda não foi inicializado.")

        async with self.lock:
            try:
                await self.connection.execute("BEGIN IMMEDIATE")

                await self._add_fragments_locked(
                    server_id,
                    user_id,
                    amount,
                    transaction_type,
                    description
                )

                await self.connection.commit()

            except Exception:
                await self.connection.rollback()
                raise

    async def _add_fragments_locked(
        self,
        server_id: int,
        user_id: int,
        amount: int,
        transaction_type: str,
        description: str = ""
    ):
        """Credita fragmentos sem trava nem commit próprios.

        Quem chama já detém ``self.lock`` e uma transação aberta
        (ex.: o resgate de missão) e decide commit/rollback. Nunca
        chamar ``add_fragments`` de dentro da trava: ``asyncio.Lock``
        não é reentrante e travaria.
        """
        await self.connection.execute(
            """
            INSERT OR IGNORE INTO fragment_wallets
            (server_id, user_id, balance)
            VALUES (?, ?, 0)
            """,
            (server_id, user_id),
        )

        await self.connection.execute(
            """
            UPDATE fragment_wallets
            SET balance = balance + ?
            WHERE server_id = ? AND user_id = ?
            """,
            (amount, server_id, user_id),
        )

        await self.connection.execute(
            """
            INSERT INTO fragment_transactions
            (server_id, user_id, amount, transaction_type, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                server_id,
                user_id,
                amount,
                transaction_type,
                description
            ),
        )

    async def save_foundation_dm(
        self,
        invite_id: int,
        channel_id: int,
        message_id: int
    ):
        await self.execute(
            """
            UPDATE guild_foundation_invites
            SET dm_channel_id = ?, dm_message_id = ?
            WHERE id = ?
            """,
            (channel_id, message_id, invite_id),
        )

    async def get_pending_foundation_invites(self):
        return await self.fetch_all("""
            SELECT
                i.id AS invite_id,
                i.foundation_id,
                i.invited_user_id,
                f.server_id,
                f.leader_id,
                f.name,
                f.tag,
                f.description,
                f.expires_at
            FROM guild_foundation_invites i
            INNER JOIN guild_foundations f
                ON f.id = i.foundation_id
            WHERE i.status = 'pending'
              AND f.status = 'pending'
        """)

    async def respond_to_foundation_invite(
        self,
        foundation_id: int,
        invite_id: int,
        user_id: int,
        decision: str
    ) -> dict:
        if decision not in {"accepted", "declined"}:
            raise ValueError("Resposta de convite inválida.")

        if self.connection is None:
            raise RuntimeError("Banco de dados ainda não foi inicializado.")

        async with self.lock:
            try:
                await self.connection.execute("BEGIN IMMEDIATE")

                cursor = await self.connection.execute(
                    "SELECT * FROM guild_foundations WHERE id = ?",
                    (foundation_id,),
                )
                foundation = await cursor.fetchone()

                if not foundation or foundation["status"] != "pending":
                    await self.connection.rollback()
                    return {"status": "unavailable"}

                from datetime import datetime, timezone

                expires_at = datetime.fromisoformat(foundation["expires_at"])

                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)

                if datetime.now(timezone.utc) >= expires_at:
                    await self.connection.execute(
                        """
                        UPDATE guild_foundations
                        SET status = 'expired'
                        WHERE id = ?
                        """,
                        (foundation_id,),
                    )

                    await self.connection.commit()

                    return {
                        "status": "expired",
                        "leader_id": foundation["leader_id"]
                    }

                cursor = await self.connection.execute(
                    """
                    SELECT *
                    FROM guild_foundation_invites
                    WHERE id = ?
                      AND foundation_id = ?
                      AND invited_user_id = ?
                    """,
                    (invite_id, foundation_id, user_id),
                )
                invite = await cursor.fetchone()

                if not invite or invite["status"] != "pending":
                    await self.connection.rollback()

                    return {
                        "status": "already_responded",
                        "leader_id": foundation["leader_id"]
                    }

                cursor = await self.connection.execute(
                    """
                    SELECT user_id
                    FROM guild_members
                    WHERE server_id = ? AND user_id = ?
                    """,
                    (foundation["server_id"], user_id),
                )

                if decision == "accepted" and await cursor.fetchone():
                    await self.connection.rollback()

                    return {
                        "status": "already_in_guild",
                        "leader_id": foundation["leader_id"]
                    }

                responded_at = datetime.now(timezone.utc).isoformat()

                await self.connection.execute(
                    """
                    UPDATE guild_foundation_invites
                    SET status = ?, responded_at = ?
                    WHERE id = ? AND status = 'pending'
                    """,
                    (decision, responded_at, invite_id),
                )

                if decision == "declined":
                    await self.connection.execute(
                        """
                        UPDATE guild_foundations
                        SET status = 'rejected'
                        WHERE id = ?
                        """,
                        (foundation_id,),
                    )

                    await self.connection.execute(
                        """
                        UPDATE guild_foundation_invites
                        SET status = 'cancelled'
                        WHERE foundation_id = ?
                          AND status = 'pending'
                        """,
                        (foundation_id,),
                    )

                    await self.connection.commit()

                    return {
                        "status": "declined",
                        "leader_id": foundation["leader_id"],
                        "name": foundation["name"],
                        "tag": foundation["tag"],
                        "responding_user_id": user_id,
                    }

                cursor = await self.connection.execute(
                    """
                    SELECT invited_user_id
                    FROM guild_foundation_invites
                    WHERE foundation_id = ?
                      AND status = 'accepted'
                    """,
                    (foundation_id,),
                )
                accepted_rows = await cursor.fetchall()

                if len(accepted_rows) < 2:
                    await self.connection.commit()

                    return {
                        "status": "one_accepted",
                        "leader_id": foundation["leader_id"],
                        "accepted_count": len(accepted_rows),
                        "name": foundation["name"],
                        "tag": foundation["tag"],
                        "responding_user_id": user_id,
                    }

                server_id = foundation["server_id"]
                leader_id = foundation["leader_id"]

                member_ids = [
                    leader_id,
                    *[row["invited_user_id"] for row in accepted_rows]
                ]

                if len(set(member_ids)) != 3:
                    raise ValueError(
                        "A fundação não possui três integrantes distintos."
                    )

                cursor = await self.connection.execute(
                    """
                    SELECT xp
                    FROM member_xp
                    WHERE guild_id = ? AND user_id = ?
                    """,
                    (server_id, leader_id),
                )
                xp_row = await cursor.fetchone()

                total_xp = xp_row["xp"] if xp_row else 0
                level = 1
                remaining = total_xp

                while level < 80:
                    required = 100 + 35 * level

                    if remaining < required:
                        break

                    remaining -= required
                    level += 1

                if level < 15:
                    raise ValueError(
                        "O fundador não possui mais o nível mínimo 15."
                    )

                for member_id in member_ids:
                    cursor = await self.connection.execute(
                        """
                        SELECT 1
                        FROM guild_members
                        WHERE server_id = ? AND user_id = ?
                        """,
                        (server_id, member_id),
                    )

                    if await cursor.fetchone():
                        raise ValueError(
                            "Um dos fundadores já pertence a outra guilda."
                        )

                cursor = await self.connection.execute(
                    """
                    SELECT balance
                    FROM fragment_wallets
                    WHERE server_id = ? AND user_id = ?
                    """,
                    (server_id, leader_id),
                )
                wallet = await cursor.fetchone()

                if not wallet or wallet["balance"] < 500:
                    raise ValueError(
                        "O fundador não possui os 500 Fragmentos necessários."
                    )

                await self.connection.execute(
                    """
                    UPDATE fragment_wallets
                    SET balance = balance - 500
                    WHERE server_id = ?
                      AND user_id = ?
                      AND balance >= 500
                    """,
                    (server_id, leader_id),
                )

                cursor = await self.connection.execute(
                    """
                    INSERT INTO guilds (
                        server_id,
                        name,
                        tag,
                        description,
                        leader_id,
                        treasury,
                        max_members
                    )
                    VALUES (?, ?, ?, ?, ?, 0, 10)
                    """,
                    (
                        server_id,
                        foundation["name"],
                        foundation["tag"],
                        foundation["description"] or "",
                        leader_id
                    ),
                )

                guild_id = cursor.lastrowid

                for member_id in member_ids:
                    role = "leader" if member_id == leader_id else "member"

                    await self.connection.execute(
                        """
                        INSERT INTO guild_members (
                            guild_id,
                            server_id,
                            user_id,
                            role
                        )
                        VALUES (?, ?, ?, ?)
                        """,
                        (guild_id, server_id, member_id, role),
                    )

                await self.connection.execute(
                    """
                    INSERT INTO fragment_transactions (
                        server_id,
                        user_id,
                        amount,
                        transaction_type,
                        description
                    )
                    VALUES (?, ?, -500, 'guild_creation', ?)
                    """,
                    (
                        server_id,
                        leader_id,
                        f"Fundação da guilda {foundation['name']}"
                    ),
                )

                await self.connection.execute(
                    """
                    UPDATE guild_foundations
                    SET status = 'completed'
                    WHERE id = ? AND status = 'pending'
                    """,
                    (foundation_id,),
                )

                await self.connection.execute(
                    """
                    UPDATE guild_foundation_invites
                    SET status = 'completed'
                    WHERE foundation_id = ?
                      AND status = 'accepted'
                    """,
                    (foundation_id,),
                )

                await self.connection.commit()

                return {
                    "status": "completed",
                    "guild_id": guild_id,
                    "server_id": server_id,
                    "leader_id": leader_id,
                    "member_ids": member_ids,
                    "name": foundation["name"],
                    "tag": foundation["tag"],
                    "responding_user_id": user_id,
                }

            except Exception:
                await self.connection.rollback()
                raise

    async def create_guild(
        self,
        server_id: int,
        name: str,
        tag: str,
        leader_id: int,
        founding_members: list[int],
        description: str = ""
    ) -> int:
        if self.connection is None:
            raise RuntimeError("Banco de dados ainda não foi inicializado.")

        name = name.strip()
        tag = tag.strip().upper()
        members = list(dict.fromkeys(founding_members))

        if not name or len(name) > 32:
            raise ValueError("O nome deve ter entre 1 e 32 caracteres.")

        if not tag or len(tag) > 5:
            raise ValueError("A sigla deve ter entre 1 e 5 caracteres.")

        if len(members) != 3 or leader_id not in members:
            raise ValueError(
                "A fundação exige exatamente três integrantes, incluindo o líder."
            )

        async with self.lock:
            try:
                await self.connection.execute("BEGIN IMMEDIATE")

                cursor = await self.connection.execute(
                    """
                    SELECT xp
                    FROM member_xp
                    WHERE guild_id = ? AND user_id = ?
                    """,
                    (server_id, leader_id),
                )
                row = await cursor.fetchone()

                xp = row["xp"] if row else 0
                level = 1
                remaining = xp

                while level < 80 and remaining >= 100 + 35 * level:
                    remaining -= 100 + 35 * level
                    level += 1

                if level < 15:
                    raise ValueError(
                        "O fundador precisa alcançar o nível 15."
                    )

                for user_id in members:
                    cursor = await self.connection.execute(
                        """
                        SELECT 1
                        FROM guild_members
                        WHERE server_id = ? AND user_id = ?
                        """,
                        (server_id, user_id),
                    )

                    if await cursor.fetchone():
                        raise ValueError(
                            "Um dos integrantes já pertence a uma guilda."
                        )

                cursor = await self.connection.execute(
                    """
                    UPDATE fragment_wallets
                    SET balance = balance - 500
                    WHERE server_id = ?
                      AND user_id = ?
                      AND balance >= 500
                    """,
                    (server_id, leader_id),
                )

                if cursor.rowcount == 0:
                    raise ValueError(
                        "O fundador não possui 500 Fragmentos do Caos."
                    )

                cursor = await self.connection.execute(
                    """
                    INSERT INTO guilds (
                        server_id,
                        name,
                        tag,
                        description,
                        leader_id,
                        treasury,
                        max_members
                    )
                    VALUES (?, ?, ?, ?, ?, 0, 10)
                    """,
                    (server_id, name, tag, description, leader_id),
                )

                guild_id = cursor.lastrowid

                for user_id in members:
                    await self.connection.execute(
                        """
                        INSERT INTO guild_members (
                            guild_id,
                            server_id,
                            user_id,
                            role
                        )
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            guild_id,
                            server_id,
                            user_id,
                            "leader" if user_id == leader_id else "member"
                        ),
                    )

                await self.connection.execute(
                    """
                    INSERT INTO fragment_transactions (
                        server_id,
                        user_id,
                        amount,
                        transaction_type,
                        description
                    )
                    VALUES (?, ?, -500, 'guild_creation', ?)
                    """,
                    (server_id, leader_id, f"Fundação da guilda {name}"),
                )

                await self.connection.commit()
                return guild_id

            except Exception:
                await self.connection.rollback()
                raise
