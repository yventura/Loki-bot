import logging

import discord
from discord import app_commands
from discord.ext import commands

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from cogs.community_manager import calculate_level, rank_change


logger = logging.getLogger(__name__)
TZ = ZoneInfo("America/Sao_Paulo")


class QuestManager(commands.Cog):
    """Sistema de missões diárias e semanais do LOKI."""

    quest_group = app_commands.Group(
        name="quest",
        description="Missões e desafios da Jornada do Caos."
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db
        # (guild, user, tipo, início diário, início semanal) cujas
        # missões já estão todas concluídas: nem vai ao banco.
        self._completed_cache: set[tuple[int, int, str, str, str]] = set()

    async def cog_load(self):
        await self.create_tables()

    async def create_tables(self):
        await self.db.execute("""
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
            )
        """)

        await self.db.execute("""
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
            )
        """)

    async def seed_quests(self, guild_id: int):
        now = datetime.now(TZ).isoformat()

        quests = [
            (
                "daily_messages",
                "Presença no Caos",
                "Envie 10 mensagens válidas no servidor.",
                "daily",
                "message",
                10,
                100,
                10
            ),
            (
                "daily_xp",
                "Energia Caótica",
                "Conquiste 50 XP através da Jornada do Caos.",
                "daily",
                "xp",
                50,
                75,
                10
            ),
            (
                "daily_commands",
                "Agente da Desordem",
                "Utilize 3 comandos do LOKI.",
                "daily",
                "command",
                3,
                100,
                15
            ),
            (
                "weekly_messages",
                "Figura Conhecida",
                "Envie 100 mensagens válidas durante a semana.",
                "weekly",
                "message",
                100,
                500,
                50
            ),
            (
                "weekly_xp",
                "Ascensão do Caos",
                "Conquiste 500 XP através da Jornada do Caos.",
                "weekly",
                "xp",
                500,
                350,
                40
            ),
            (
                "weekly_commands",
                "Comandante do Caos",
                "Utilize 20 comandos do LOKI durante a semana.",
                "weekly",
                "command",
                20,
                400,
                50
            )
        ]

        # Uma transação só, em vez de um commit por missão.
        async with self.db.lock:
            try:
                await self.db.connection.executemany("""
                    INSERT OR IGNORE INTO loki_quests (
                        guild_id,
                        quest_key,
                        name,
                        description,
                        period_type,
                        quest_type,
                        target,
                        reward_xp,
                        reward_fragments,
                        active,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """, [(guild_id, *quest, now) for quest in quests])
                await self.db.connection.commit()
            except Exception:
                await self.db.connection.rollback()
                raise

    @commands.Cog.listener()
    async def on_ready(self):
        for guild in self.bot.guilds:
            await self.seed_quests(guild.id)
            # Resgate automático também para quem concluiu antes
            # desta mudança (ou com o bot fora do ar): paga o que
            # estiver concluído e não resgatado no período vigente.
            # Períodos expirados não são pagos. Só log, sem aviso
            # em canal.
            try:
                paid = await self.sweep_unclaimed(guild.id)
            except Exception:
                logger.exception(
                    "Varredura de resgates automáticos falhou "
                    "na guilda %s.",
                    guild.id
                )
                continue
            if paid:
                logger.info(
                    "Resgate automático (varredura de subida): "
                    "%s missão(ões) paga(s) na guilda %s: %s",
                    len(paid),
                    guild.id,
                    ", ".join(
                        f"{item['quest_key']} "
                        f"(+{item['reward_xp']} XP, "
                        f"+{item['reward_fragments']} fragmentos)"
                        for item in paid
                    )
                )

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        await self.seed_quests(guild.id)

    def get_period_start(self, period_type: str) -> str:
        today = datetime.now(TZ).date()

        if period_type == "daily":
            return today.isoformat()

        monday = today - timedelta(days=today.weekday())
        return monday.isoformat()

    async def ensure_progress(
        self,
        guild_id: int,
        user_id: int,
        period_type: str
    ):
        period_start = self.get_period_start(period_type)

        # Cria as linhas que faltam numa única instrução/commit.
        await self.db.execute("""
            INSERT OR IGNORE INTO loki_quest_progress (
                guild_id,
                user_id,
                quest_key,
                period_start
            )
            SELECT guild_id, ?, quest_key, ?
            FROM loki_quests
            WHERE guild_id = ?
              AND period_type = ?
              AND active = 1
        """, (user_id, period_start, guild_id, period_type))

    async def update_progress(
        self,
        guild_id: int,
        user_id: int,
        quest_type: str,
        amount: int = 1
    ):
        # Retorna (paid, rank_up): missões pagas e a troca de
        # patente causada pelas recompensas, se houve.
        if amount <= 0:
            return [], None

        daily_start = self.get_period_start("daily")
        weekly_start = self.get_period_start("weekly")
        cache_key = (guild_id, user_id, quest_type, daily_start, weekly_start)
        if cache_key in self._completed_cache:
            return [], None

        now = datetime.now(TZ).isoformat()
        db = self.db

        # Tudo numa transação só: cria linhas que faltam, avança o
        # progresso diário e semanal, paga automaticamente o que
        # tiver concluído (com cascata para as missões de XP) e
        # faz um único commit. (Antes eram ~12 operações e 8
        # commits por mensagem.)
        async with db.lock:
            try:
                await db.connection.execute("BEGIN IMMEDIATE")
                row = await self._update_progress_locked(
                    guild_id, user_id, quest_type, amount,
                    daily_start, weekly_start, now
                )
                paid, xp_all_completed, rank_up = (
                    await self._pay_completed_locked(
                        guild_id, user_id,
                        daily_start, weekly_start, now
                    )
                )
                await db.connection.commit()
            except Exception:
                await db.connection.rollback()
                raise

        # Só entra no cache se existiam missões e nenhuma ficou pendente
        # (evita marcar como concluído antes do seed das missões).
        if row is not None and row["total"] and not row["pending"]:
            self._completed_cache.add(cache_key)
        if xp_all_completed:
            self._completed_cache.add(
                (guild_id, user_id, "xp", daily_start, weekly_start)
            )

        return paid, rank_up

    async def _update_progress_locked(
        self,
        guild_id: int,
        user_id: int,
        quest_type: str,
        amount: int,
        daily_start: str,
        weekly_start: str,
        now: str
    ):
        """Avança o progresso sem trava nem commit próprios.

        Quem chama já detém ``db.lock`` e uma transação aberta e
        decide commit/rollback (e o cache de concluídas, a partir da
        linha retornada). Nunca chamar ``update_progress`` de dentro
        da trava: ``asyncio.Lock`` não é reentrante e travaria.
        """
        db = self.db
        await db.connection.execute("""
            INSERT OR IGNORE INTO loki_quest_progress (
                guild_id, user_id, quest_key, period_start
            )
            SELECT
                guild_id,
                ?,
                quest_key,
                CASE period_type WHEN 'daily' THEN ? ELSE ? END
            FROM loki_quests
            WHERE guild_id = ?
              AND quest_type = ?
              AND active = 1
        """, (user_id, daily_start, weekly_start, guild_id, quest_type))

        await db.connection.execute("""
            UPDATE loki_quest_progress
            SET
                progress = MIN(
                    progress + ?,
                    (
                        SELECT target FROM loki_quests
                        WHERE loki_quests.guild_id = loki_quest_progress.guild_id
                          AND loki_quests.quest_key = loki_quest_progress.quest_key
                    )
                ),
                completed = CASE
                    WHEN progress + ? >= (
                        SELECT target FROM loki_quests
                        WHERE loki_quests.guild_id = loki_quest_progress.guild_id
                          AND loki_quests.quest_key = loki_quest_progress.quest_key
                    ) THEN 1
                    ELSE completed
                END,
                completed_at = CASE
                    WHEN completed = 0 AND progress + ? >= (
                        SELECT target FROM loki_quests
                        WHERE loki_quests.guild_id = loki_quest_progress.guild_id
                          AND loki_quests.quest_key = loki_quest_progress.quest_key
                    ) THEN ?
                    ELSE completed_at
                END
            WHERE guild_id = ?
              AND user_id = ?
              AND completed = 0
              AND quest_key IN (
                  SELECT quest_key FROM loki_quests
                  WHERE guild_id = ?
                    AND quest_type = ?
                    AND active = 1
              )
              AND period_start IN (?, ?)
        """, (
            amount, amount, amount, now,
            guild_id, user_id,
            guild_id, quest_type,
            daily_start, weekly_start,
        ))

        cursor = await db.connection.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN p.completed = 0 THEN 1 ELSE 0 END) AS pending
            FROM loki_quests q
            INNER JOIN loki_quest_progress p
                ON p.guild_id = q.guild_id
                AND p.quest_key = q.quest_key
                AND p.user_id = ?
                AND p.period_start = CASE q.period_type
                    WHEN 'daily' THEN ? ELSE ? END
            WHERE q.guild_id = ?
              AND q.quest_type = ?
              AND q.active = 1
        """, (user_id, daily_start, weekly_start, guild_id, quest_type))
        return await cursor.fetchone()

    async def _pay_completed_locked(
        self,
        guild_id: int,
        user_id: int,
        daily_start: str,
        weekly_start: str,
        now: str
    ):
        """Paga missões concluídas e não resgatadas do período atual.

        Resgate automático: quem chama já detém ``db.lock`` e uma
        transação aberta. Cada pagamento é um UPDATE condicional
        (``claimed = 0``) com checagem de ``rowcount``, então
        concorrência nunca paga em dobro. O XP de recompensa avança
        as missões de XP (Energia Caótica/Ascensão) — XP de
        mensagem NÃO conta para elas, decisão do Yuri — e o loop
        repete até não restar concluída sem resgate no período
        vigente, pagando a cascata na mesma transação. Períodos
        expirados nunca entram: a busca só olha o início diário e
        o semanal atuais.

        Retorna ``(paid, xp_all_completed, rank_up)``: a lista de
        missões pagas (dicts com quest_key/name/period_type/
        reward_xp/reward_fragments), se as missões de XP ficaram
        todas concluídas (para o cache de quem chama, após o
        commit) e a troca de patente causada pelo XP pago, se
        houve (decisão do Yuri: level-up comum não avisa).
        """
        db = self.db
        xp_cache_key = (guild_id, user_id, "xp", daily_start, weekly_start)
        paid = []
        xp_all_completed = xp_cache_key in self._completed_cache
        cursor = await db.connection.execute(
            "SELECT xp FROM member_xp WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        xp_row_before = await cursor.fetchone()
        old_level = calculate_level(
            xp_row_before["xp"] if xp_row_before else 0
        )

        while True:
            cursor = await db.connection.execute("""
                SELECT
                    q.quest_key,
                    q.name,
                    q.period_type,
                    q.reward_xp,
                    q.reward_fragments,
                    p.period_start
                FROM loki_quests q
                INNER JOIN loki_quest_progress p
                    ON p.guild_id = q.guild_id
                    AND p.quest_key = q.quest_key
                WHERE q.guild_id = ?
                  AND p.user_id = ?
                  AND q.active = 1
                  AND p.completed = 1
                  AND p.claimed = 0
                  AND p.period_start = CASE q.period_type
                      WHEN 'daily' THEN ? ELSE ? END
                ORDER BY q.period_type, q.quest_key
            """, (guild_id, user_id, daily_start, weekly_start))
            pending = await cursor.fetchall()
            if not pending:
                break

            progressed = False
            for quest in pending:
                cursor = await db.connection.execute("""
                    UPDATE loki_quest_progress
                    SET
                        claimed = 1,
                        claimed_at = ?
                    WHERE guild_id = ?
                      AND user_id = ?
                      AND quest_key = ?
                      AND period_start = ?
                      AND completed = 1
                      AND claimed = 0
                """, (
                    now,
                    guild_id,
                    user_id,
                    quest["quest_key"],
                    quest["period_start"]
                ))

                # Quem decide é o UPDATE condicional: se nenhuma
                # linha mudou, outro resgate venceu e nada é pago.
                if cursor.rowcount != 1:
                    continue

                progressed = True
                if quest["reward_fragments"] > 0:
                    await db._add_fragments_locked(
                        guild_id,
                        user_id,
                        quest["reward_fragments"],
                        "quest_reward",
                        f"Conclusão da missão: {quest['name']}"
                    )

                if quest["reward_xp"] > 0:
                    await self._add_quest_xp_locked(
                        guild_id,
                        user_id,
                        quest["reward_xp"],
                        quest["quest_key"]
                    )

                    # Cascata: o XP da recompensa avança as
                    # missões de XP, respeitando o cache. Se isso
                    # concluir alguma, a próxima volta do loop
                    # paga ela também, na mesma transação.
                    if not xp_all_completed:
                        xp_row = await self._update_progress_locked(
                            guild_id,
                            user_id,
                            "xp",
                            quest["reward_xp"],
                            daily_start,
                            weekly_start,
                            now
                        )
                        if (
                            xp_row is not None
                            and xp_row["total"]
                            and not xp_row["pending"]
                        ):
                            xp_all_completed = True

                paid.append({
                    "quest_key": quest["quest_key"],
                    "name": quest["name"],
                    "period_type": quest["period_type"],
                    "reward_xp": quest["reward_xp"],
                    "reward_fragments": quest["reward_fragments"],
                })

            # Sem progresso numa volta inteira (tudo já tinha sido
            # resgatado por outro caminho): para, sem loop infinito.
            if not progressed:
                break

        rank_up = None
        if paid:
            cursor = await db.connection.execute(
                "SELECT xp FROM member_xp "
                "WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            )
            xp_row_after = await cursor.fetchone()
            new_level = calculate_level(
                xp_row_after["xp"] if xp_row_after else 0
            )
            rank_up = rank_change(old_level, new_level)

        return paid, xp_all_completed, rank_up

    async def sweep_unclaimed(self, guild_id: int):
        """Paga concluídas não resgatadas do período vigente.

        Varredura de subida: todos os usuários da guilda, só
        período diário/semanal atual — expirado não paga. Retorna
        a lista de missões pagas (com user_id), para log/teste.
        Idempotente: rodar de novo não paga nada duas vezes.
        """
        daily_start = self.get_period_start("daily")
        weekly_start = self.get_period_start("weekly")
        now = datetime.now(TZ).isoformat()
        db = self.db

        rows = await db.fetch_all("""
            SELECT DISTINCT p.user_id
            FROM loki_quests q
            INNER JOIN loki_quest_progress p
                ON p.guild_id = q.guild_id
                AND p.quest_key = q.quest_key
            WHERE q.guild_id = ?
              AND q.active = 1
              AND p.completed = 1
              AND p.claimed = 0
              AND p.period_start = CASE q.period_type
                  WHEN 'daily' THEN ? ELSE ? END
        """, (guild_id, daily_start, weekly_start))

        paid_all = []
        for row in rows:
            user_id = row["user_id"]
            async with db.lock:
                try:
                    await db.connection.execute("BEGIN IMMEDIATE")
                    paid, xp_all_completed, rank_up = (
                        await self._pay_completed_locked(
                            guild_id, user_id,
                            daily_start, weekly_start, now
                        )
                    )
                    await db.connection.commit()
                except Exception:
                    await db.connection.rollback()
                    raise
            if rank_up:
                # Varredura de subida é só log, sem aviso no canal.
                logger.info(
                    "Varredura: usuário %s subiu para o nível %s "
                    "e virou %s.",
                    user_id, rank_up["level"], rank_up["rank"],
                )
            if xp_all_completed:
                self._completed_cache.add(
                    (guild_id, user_id, "xp", daily_start, weekly_start)
                )
            paid_all.extend(
                {**item, "user_id": user_id} for item in paid
            )

        return paid_all

    async def _notify_paid(
        self, channel, mention: str, paid, rank_up=None
    ):
        """Avisa no canal só os grandes acontecimentos.

        Decisão do Yuri: diária concluída e level-up comum pagam
        em silêncio. O canal só é avisado quando uma missão
        semanal fecha (inclusive pela cascata) ou quando a
        patente muda — se os dois acontecerem juntos, sai uma
        mensagem só combinando os dois.
        """
        if channel is None or (not paid and not rank_up):
            return
        weekly = [
            item for item in paid
            if item.get("period_type") == "weekly"
        ]
        if not weekly and not rank_up:
            return
        lines = [
            f"🏆 {mention} missão semanal concluída: "
            f"**{item['name']}** "
            f"(+{item['reward_xp']} XP, "
            f"+{item['reward_fragments']} Fragmentos do Caos) "
            f"— recompensa paga automaticamente."
            for item in weekly
        ]
        if weekly and len(paid) > len(weekly):
            total_xp = sum(item["reward_xp"] for item in paid)
            total_fragments = sum(
                item["reward_fragments"] for item in paid
            )
            lines.append(
                f"Total pago agora (com as diárias): "
                f"+{total_xp} XP, "
                f"+{total_fragments} Fragmentos do Caos."
            )
        if rank_up:
            lines.append(
                f"✨ {mention} alcançou o "
                f"**nível {rank_up['level']}** e agora é "
                f"**{rank_up['rank']}**!"
            )
        try:
            await channel.send("\n".join(lines))
        except Exception:
            logger.warning(
                "Não consegui avisar o resgate automático no canal.",
                exc_info=True
            )

    async def record_xp(
        self,
        guild_id: int,
        user_id: int,
        amount: int
    ):
        return await self.update_progress(
            guild_id,
            user_id,
            "xp",
            amount
        )

    async def get_quests(
        self,
        guild_id: int,
        user_id: int,
        period_type: str
    ):
        period_start = self.get_period_start(period_type)

        await self.ensure_progress(
            guild_id,
            user_id,
            period_type
        )

        return await self.db.fetch_all("""
            SELECT
                q.quest_key,
                q.name,
                q.description,
                q.period_type,
                q.quest_type,
                q.target,
                q.reward_xp,
                q.reward_fragments,
                COALESCE(p.progress, 0) AS progress,
                COALESCE(p.completed, 0) AS completed,
                COALESCE(p.claimed, 0) AS claimed
            FROM loki_quests q
            LEFT JOIN loki_quest_progress p
                ON p.guild_id = q.guild_id
                AND p.quest_key = q.quest_key
                AND p.user_id = ?
                AND p.period_start = ?
            WHERE q.guild_id = ?
              AND q.period_type = ?
              AND q.active = 1
            ORDER BY q.quest_key
        """, (
            user_id,
            period_start,
            guild_id,
            period_type
        ))

    def build_quest_embed(self, quests, period_type: str):
        title = (
            "📜 Missões Diárias"
            if period_type == "daily"
            else "📜 Missões Semanais"
        )

        embed = discord.Embed(
            title=title,
            description=(
                "Complete desafios e receba recompensas "
                "pela sua participação no Server do Caos. "
                "A recompensa é paga automaticamente ao concluir."
            ),
            color=discord.Color.dark_purple()
        )

        if not quests:
            embed.description = "Nenhuma missão disponível."
            return embed

        for quest in quests:
            progress = quest["progress"]
            target = quest["target"]

            percentage = min(
                int(progress / target * 100),
                100
            )

            filled = int(percentage / 10)
            progress_bar = "🟩" * filled + "⬛" * (10 - filled)

            if quest["claimed"]:
                status = "✅ Recompensa recebida automaticamente"
            elif quest["completed"]:
                status = (
                    "🏆 Missão concluída! "
                    "A recompensa é paga automaticamente."
                )
            else:
                status = "⏳ Em andamento"

            embed.add_field(
                name=quest["name"],
                value=(
                    f"{quest['description']}\n\n"
                    f"{progress_bar} **{percentage}%**\n"
                    f"Progresso: **{progress}/{target}**\n"
                    f"Recompensa: **{quest['reward_xp']} XP** "
                    f"e **{quest['reward_fragments']} Fragmentos**\n"
                    f"{status}"
                ),
                inline=False
            )

        embed.set_footer(
            text="LOKI • A ordem é opcional. O caos é obrigatório."
        )

        return embed

    async def claim_quest(
        self,
        guild_id: int,
        user_id: int,
        quest_key: str
    ):
        period_type = (
            "daily"
            if quest_key.startswith("daily_")
            else "weekly"
        )

        period_start = self.get_period_start(period_type)
        daily_start = self.get_period_start("daily")
        weekly_start = self.get_period_start("weekly")
        xp_cache_key = (guild_id, user_id, "xp", daily_start, weekly_start)
        now = datetime.now(TZ).isoformat()
        db = self.db

        if db.connection is None:
            raise RuntimeError("Banco de dados ainda não foi inicializado.")

        # Resgate manual é só reserva: o normal é o automático
        # pagar ao concluir. Se ainda houver concluída sem
        # resgate no período vigente, paga aqui — com a mesma
        # cascata — usando o mesmo loop atômico. Dentro da trava,
        # só db.connection e os helpers *_locked: db.execute/
        # fetch_*/add_fragments/add_quest_xp tentariam pegar a
        # mesma trava, que não é reentrante, e travaria.
        async with db.lock:
            try:
                await db.connection.execute("BEGIN IMMEDIATE")

                cursor = await db.connection.execute("""
                    SELECT
                        q.name,
                        q.reward_xp,
                        q.reward_fragments,
                        p.completed,
                        p.claimed
                    FROM loki_quests q
                    INNER JOIN loki_quest_progress p
                        ON p.guild_id = q.guild_id
                        AND p.quest_key = q.quest_key
                    WHERE q.guild_id = ?
                      AND q.quest_key = ?
                      AND p.user_id = ?
                      AND p.period_start = ?
                      AND q.active = 1
                """, (
                    guild_id,
                    quest_key,
                    user_id,
                    period_start
                ))
                quest = await cursor.fetchone()

                if not quest:
                    await db.connection.rollback()
                    return False, "Essa missão não está disponível neste período."

                if quest["claimed"]:
                    await db.connection.rollback()
                    return False, (
                        "Você já resgatou essa recompensa. "
                        "Missões concluídas são pagas automaticamente."
                    )

                if not quest["completed"]:
                    await db.connection.rollback()
                    return False, "Você ainda não concluiu essa missão."

                paid, xp_all_completed, rank_up = (
                    await self._pay_completed_locked(
                        guild_id, user_id,
                        daily_start, weekly_start, now
                    )
                )

                if quest_key not in {item["quest_key"] for item in paid}:
                    await db.connection.rollback()
                    return False, "Não foi possível confirmar o resgate."

                await db.connection.commit()
            except Exception:
                await db.connection.rollback()
                raise

        # Cache de concluídas só depois do commit, como no
        # update_progress.
        if xp_all_completed:
            self._completed_cache.add(xp_cache_key)

        message = (
            f"Missão **{quest['name']}** resgatada!\n"
            f"Recompensas: **{quest['reward_xp']} XP** "
            f"e **{quest['reward_fragments']} Fragmentos do Caos**."
        )
        extras = [
            item for item in paid if item["quest_key"] != quest_key
        ]
        if extras:
            message += "\nTambém pagas automaticamente: " + ", ".join(
                f"**{item['name']}** (+{item['reward_xp']} XP, "
                f"+{item['reward_fragments']} Fragmentos)"
                for item in extras
            )
        if rank_up:
            message += (
                f"\n✨ Nova patente: **{rank_up['rank']}** "
                f"(nível {rank_up['level']})!"
            )
        return True, message

    async def add_quest_xp(
        self,
        guild_id: int,
        user_id: int,
        amount: int,
        quest_key: str
    ):
        db = self.db

        if db.connection is None:
            raise RuntimeError("Banco de dados ainda não foi inicializado.")

        async with db.lock:
            try:
                await db.connection.execute("BEGIN IMMEDIATE")
                old_level, new_level = (
                    await self._add_quest_xp_locked(
                        guild_id,
                        user_id,
                        amount,
                        quest_key
                    )
                )
                await db.connection.commit()
            except Exception:
                await db.connection.rollback()
                raise

        _, cascade_rank_up = await self.update_progress(
            guild_id,
            user_id,
            "xp",
            amount
        )
        # Patente final vs. inicial, cobrindo a cascata.
        final_level = (
            cascade_rank_up["level"] if cascade_rank_up else new_level
        )
        return rank_change(old_level, final_level)

    async def _add_quest_xp_locked(
        self,
        guild_id: int,
        user_id: int,
        amount: int,
        quest_key: str
    ):
        """Credita o XP sem trava nem commit próprios.

        Quem chama já detém ``db.lock`` e uma transação aberta e
        decide commit/rollback; o avanço das missões de XP
        (``update_progress``/``_update_progress_locked``) também é
        de quem chama. Nunca chamar ``add_quest_xp`` de dentro da
        trava: ``asyncio.Lock`` não é reentrante e travaria.
        """
        connection = self.db.connection

        await connection.execute("""
            INSERT OR IGNORE INTO member_xp (
                guild_id,
                user_id,
                xp,
                level
            )
            VALUES (?, ?, 0, 1)
        """, (guild_id, user_id))

        cursor = await connection.execute("""
            SELECT xp FROM member_xp
            WHERE guild_id = ? AND user_id = ?
        """, (guild_id, user_id))
        row_before = await cursor.fetchone()
        old_level = calculate_level(
            row_before["xp"] if row_before else 0
        )

        await connection.execute("""
            UPDATE member_xp
            SET xp = xp + ?
            WHERE guild_id = ?
              AND user_id = ?
        """, (amount, guild_id, user_id))

        await connection.execute("""
            INSERT INTO xp_transactions (
                guild_id,
                user_id,
                amount,
                source,
                reference_id
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            guild_id,
            user_id,
            amount,
            "quest",
            quest_key
        ))

        cursor = await connection.execute("""
            SELECT xp
            FROM member_xp
            WHERE guild_id = ?
              AND user_id = ?
        """, (guild_id, user_id))
        row = await cursor.fetchone()

        total_xp = row["xp"] if row else 0
        level = calculate_level(total_xp)

        await connection.execute("""
            UPDATE member_xp
            SET level = ?
            WHERE guild_id = ?
              AND user_id = ?
        """, (level, guild_id, user_id))

        return old_level, level

    async def quest_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str
    ):
        if not interaction.guild:
            return []

        daily_start = self.get_period_start("daily")
        weekly_start = self.get_period_start("weekly")

        quests = await self.db.fetch_all("""
            SELECT
                q.quest_key,
                q.name,
                q.period_type
            FROM loki_quests q
            INNER JOIN loki_quest_progress p
                ON p.guild_id = q.guild_id
                AND p.quest_key = q.quest_key
            WHERE q.guild_id = ?
              AND p.user_id = ?
              AND q.active = 1
              AND p.completed = 1
              AND p.claimed = 0
              AND (
                    (
                        q.period_type = 'daily'
                        AND p.period_start = ?
                    )
                    OR
                    (
                        q.period_type = 'weekly'
                        AND p.period_start = ?
                    )
              )
        """, (
            interaction.guild.id,
            interaction.user.id,
            daily_start,
            weekly_start
        ))

        return [
            app_commands.Choice(
                name=f"{quest['name']} ({quest['period_type']})",
                value=quest["quest_key"]
            )
            for quest in quests
            if (
                current.lower() in quest["name"].lower()
                or current.lower() in quest["quest_key"].lower()
            )
        ][:25]

    @quest_group.command(
        name="diaria",
        description="Visualiza suas missões diárias."
    )
    async def daily(self, interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message(
                "Esse comando só pode ser utilizado em servidores.",
                ephemeral=True
            )
            return

        quests = await self.get_quests(
            interaction.guild.id,
            interaction.user.id,
            "daily"
        )

        await interaction.response.send_message(
            embed=self.build_quest_embed(quests, "daily"),
            ephemeral=True
        )

    @quest_group.command(
        name="semanal",
        description="Visualiza suas missões semanais."
    )
    async def weekly(self, interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message(
                "Esse comando só pode ser utilizado em servidores.",
                ephemeral=True
            )
            return

        quests = await self.get_quests(
            interaction.guild.id,
            interaction.user.id,
            "weekly"
        )

        await interaction.response.send_message(
            embed=self.build_quest_embed(quests, "weekly"),
            ephemeral=True
        )

    @quest_group.command(
        name="resgatar",
        description="Resgata a recompensa de uma missão concluída."
    )
    @app_commands.describe(
        missao="Missão concluída que deseja resgatar."
    )
    @app_commands.autocomplete(missao=quest_autocomplete)
    async def redeem(
        self,
        interaction: discord.Interaction,
        missao: str
    ):
        if not interaction.guild:
            await interaction.response.send_message(
                "Esse comando só pode ser utilizado em servidores.",
                ephemeral=True
            )
            return

        success, message = await self.claim_quest(
            interaction.guild.id,
            interaction.user.id,
            missao
        )

        embed = discord.Embed(
            description=message,
            color=(
                discord.Color.green()
                if success
                else discord.Color.red()
            )
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    @quest_group.command(
        name="historico",
        description="Consulta suas missões resgatadas."
    )
    async def history(self, interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message(
                "Esse comando só pode ser utilizado em servidores.",
                ephemeral=True
            )
            return

        rows = await self.db.fetch_all("""
            SELECT
                q.name,
                q.period_type,
                q.reward_xp,
                q.reward_fragments,
                p.claimed_at
            FROM loki_quest_progress p
            INNER JOIN loki_quests q
                ON q.guild_id = p.guild_id
                AND q.quest_key = p.quest_key
            WHERE p.guild_id = ?
              AND p.user_id = ?
              AND p.claimed = 1
            ORDER BY p.claimed_at DESC
            LIMIT 15
        """, (
            interaction.guild.id,
            interaction.user.id
        ))

        embed = discord.Embed(
            title="📚 Histórico de Missões",
            color=discord.Color.dark_purple()
        )

        if not rows:
            embed.description = "Você ainda não resgatou nenhuma missão."
        else:
            for row in rows:
                embed.add_field(
                    name=row["name"],
                    value=(
                        f"Tipo: **{row['period_type']}**\n"
                        f"Recompensa: **{row['reward_xp']} XP** "
                        f"e **{row['reward_fragments']} Fragmentos**\n"
                        f"Resgatada: {row['claimed_at']}"
                    ),
                    inline=False
                )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    @quest_group.command(
        name="ranking",
        description="Exibe os membros que mais resgataram missões."
    )
    async def ranking(self, interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message(
                "Esse comando só pode ser utilizado em servidores.",
                ephemeral=True
            )
            return

        rows = await self.db.fetch_all("""
            SELECT
                user_id,
                COUNT(*) AS completed_quests
            FROM loki_quest_progress
            WHERE guild_id = ?
              AND claimed = 1
            GROUP BY user_id
            ORDER BY completed_quests DESC
            LIMIT 10
        """, (interaction.guild.id,))

        embed = discord.Embed(
            title="🏆 Ranking dos Agentes do Caos",
            description="Membros que mais resgataram missões.",
            color=discord.Color.gold()
        )

        if not rows:
            embed.description = "Ainda não existem missões resgatadas."
        else:
            medals = ["🥇", "🥈", "🥉"]

            for index, row in enumerate(rows):
                member = interaction.guild.get_member(row["user_id"])

                name = (
                    member.display_name
                    if member
                    else f"Usuário {row['user_id']}"
                )

                medal = (
                    medals[index]
                    if index < 3
                    else f"**{index + 1}.**"
                )

                embed.add_field(
                    name=f"{medal} {name}",
                    value=f"Missões resgatadas: **{row['completed_quests']}**",
                    inline=False
                )

        await interaction.response.send_message(embed=embed)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return

        if not message.content.strip():
            return

        paid, rank_up = await self.update_progress(
            message.guild.id,
            message.author.id,
            "message"
        )
        await self._notify_paid(
            message.channel, message.author.mention, paid, rank_up
        )

    @commands.Cog.listener()
    async def on_command(self, ctx: commands.Context):
        if not ctx.guild or not ctx.author or ctx.author.bot:
            return

        paid, rank_up = await self.update_progress(
            ctx.guild.id,
            ctx.author.id,
            "command"
        )
        await self._notify_paid(
            ctx.channel, ctx.author.mention, paid, rank_up
        )

    @commands.Cog.listener()
    async def on_app_command_completion(
        self,
        interaction: discord.Interaction,
        command: app_commands.Command
    ):
        if not interaction.guild or interaction.user.bot:
            return

        paid, rank_up = await self.update_progress(
            interaction.guild.id,
            interaction.user.id,
            "command"
        )
        await self._notify_paid(
            interaction.channel, interaction.user.mention,
            paid, rank_up
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(QuestManager(bot))