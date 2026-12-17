import hashlib
import json
import logging
import random
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)
BRAZIL_TZ = ZoneInfo("America/Sao_Paulo")
XP_MIN = 15
XP_MAX = 25
XP_COOLDOWN = 60
XP_DAILY_LIMIT = 400
MAX_LEVEL = 80
GUILD_CREATION_LEVEL = 15
GUILD_CREATION_COST = 500
GUILD_FOUNDING_MEMBERS = 3
GUILD_FOUNDATION_HOURS = 24


def calculate_level(total_xp: int) -> int:
    level, remaining = 1, max(0, total_xp)
    while level < MAX_LEVEL:
        required = 100 + 35 * level
        if remaining < required:
            break
        remaining -= required
        level += 1
    return level


def xp_for_next_level(level: int) -> int:
    return 0 if level >= MAX_LEVEL else 100 + 35 * level


def xp_progress(total_xp: int) -> tuple[int, int, int]:
    level = calculate_level(total_xp)
    if level >= MAX_LEVEL:
        return level, 0, 0
    remaining = total_xp
    for current_level in range(1, level):
        remaining -= 100 + 35 * current_level
    return level, remaining, xp_for_next_level(level)


def get_rank_name(level: int) -> str:
    if level <= 10:
        return "Mortal"
    if level <= 21:
        return "Iniciado"
    if level <= 32:
        return "Trapaceiro"
    if level <= 43:
        return "Arauto do Caos"
    if level <= 54:
        return "Semideus"
    if level <= 65:
        return "Buscador da Verdade"
    return "Aquele que Permanece"


def rank_change(old_level: int, new_level: int) -> dict | None:
    """Mudança de patente entre dois níveis, ou None.

    Decisão do Yuri: subir de nível só é grande acontecimento
    quando muda o título/patente (cruzou 11/22/33/44/55/66).
    Level-up dentro da mesma patente é silêncio total.
    """
    if new_level <= old_level:
        return None
    old_rank = get_rank_name(old_level)
    new_rank = get_rank_name(new_level)
    if old_rank == new_rank:
        return None
    return {
        "old_level": old_level,
        "level": new_level,
        "old_rank": old_rank,
        "rank": new_rank,
    }


class FoundationInviteView(discord.ui.View):
    """View persistente: os custom_ids permitem restaurar os botões após reinício."""

    def __init__(self, cog: "CommunityManager", foundation_id: int, invite_id: int):
        super().__init__(timeout=None)
        self.cog = cog
        self.foundation_id = foundation_id
        self.invite_id = invite_id
        self.accept_button.custom_id = f"loki:foundation:{foundation_id}:{invite_id}:accept"
        self.decline_button.custom_id = f"loki:foundation:{foundation_id}:{invite_id}:decline"

    @discord.ui.button(label="Aceitar", style=discord.ButtonStyle.success, emoji="✅")
    async def accept_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.handle_foundation_response(
            interaction, self.foundation_id, self.invite_id, "accepted"
        )

    @discord.ui.button(label="Recusar", style=discord.ButtonStyle.danger, emoji="❌")
    async def decline_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.handle_foundation_response(
            interaction, self.foundation_id, self.invite_id, "declined"
        )


class CommunityManager(commands.Cog):
    """Jornada do Caos, economia e Guildas do Caos."""

    guilda = app_commands.Group(name="guilda", description="Gerencie sua Guilda do Caos.")

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # Caches em memória para evitar ida ao banco em toda mensagem.
        # O banco continua sendo a fonte da verdade: os caches são
        # preenchidos a partir dele e só filtram casos óbvios.
        self._xp_last_award: dict[tuple[int, int], float] = {}
        self._xp_recent_hashes: dict[tuple[int, int], list[str]] = {}
        self._xp_channels: dict[int, set[int] | None] = {}

    async def cog_load(self) -> None:
        # As tabelas também são criadas no initialize do Database. Mantemos IF NOT EXISTS
        # para suportar instalações que ainda estejam com a versão anterior do banco.
        await self.bot.db.execute("""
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
            )
        """)
        await self.bot.db.execute("""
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
            )
        """)
        # Compatibilidade com a tabela criada antes da inclusão dos dados da DM.
        rows = await self.bot.db.fetch_all("PRAGMA table_info(guild_foundation_invites)")
        columns = {row["name"] for row in rows}
        if "dm_channel_id" not in columns:
            await self.bot.db.execute(
                "ALTER TABLE guild_foundation_invites ADD COLUMN dm_channel_id INTEGER"
            )
        if "dm_message_id" not in columns:
            await self.bot.db.execute(
                "ALTER TABLE guild_foundation_invites ADD COLUMN dm_message_id INTEGER"
            )

        # Restaura todos os componentes pendentes. Não é necessário guardar View em memória.
        pending = await self.bot.db.get_pending_foundation_invites()
        for row in pending:
            self.bot.add_view(
                FoundationInviteView(self, row["foundation_id"], row["invite_id"])
            )

    # ---------------------------------------------------------
    # CONVITES DE FUNDAÇÃO: DM, BOTÕES E NOTIFICAÇÕES
    # ---------------------------------------------------------

    def build_foundation_embed(self, row) -> discord.Embed:
        expires = datetime.fromisoformat(row["expires_at"])
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        embed = discord.Embed(
            title="🏛️ Convite para fundar uma Guilda do Caos",
            description=(
                "Você foi escolhido para participar da fundação de uma nova guilda.\n\n"
                f"**Guilda:** {row['name']} [{row['tag']}]\n"
                f"**Fundador:** <@{row['leader_id']}>\n"
                f"**Prazo:** <t:{int(expires.timestamp())}:R>\n\n"
                "A guilda só será criada quando os dois convidados aceitarem. "
                "O custo de 500 Fragmentos será pago pelo fundador principal, "
                "somente após todas as confirmações."
            ),
            color=discord.Color.dark_gold(),
        )
        embed.set_footer(text="LOKI • A ordem é opcional. O caos é obrigatório.")
        return embed

    async def send_foundation_invite_dm(self, invite_row) -> bool:
        user = self.bot.get_user(invite_row["invited_user_id"])
        if user is None:
            try:
                user = await self.bot.fetch_user(invite_row["invited_user_id"])
            except discord.HTTPException:
                return False
        foundation = await self.bot.db.fetch_one(
            "SELECT * FROM guild_foundations WHERE id = ? AND status = 'pending'",
            (invite_row["foundation_id"],),
        )
        if not foundation:
            return False
        view = FoundationInviteView(self, invite_row["foundation_id"], invite_row["invite_id"])
        try:
            message = await user.send(embed=self.build_foundation_embed(foundation), view=view)
            await self.bot.db.save_foundation_dm(
                invite_row["invite_id"], message.channel.id, message.id
            )
            return True
        except (discord.Forbidden, discord.HTTPException):
            logger.info("Não foi possível enviar DM de fundação para %s.", invite_row["invited_user_id"])
            return False

    async def notify_user(self, user_id: int, message: str) -> None:
        user = self.bot.get_user(user_id)
        if user is None:
            try:
                user = await self.bot.fetch_user(user_id)
            except discord.HTTPException:
                return
        try:
            await user.send(message)
        except (discord.Forbidden, discord.HTTPException):
            logger.info("Não foi possível enviar notificação privada para %s.", user_id)

    async def handle_foundation_response(
        self, interaction: discord.Interaction, foundation_id: int,
        invite_id: int, decision: str
    ) -> None:
        # A identidade do usuário é validada novamente dentro da transação.
        try:
            result = await self.bot.db.respond_to_foundation_invite(
                foundation_id, invite_id, interaction.user.id, decision
            )
        except ValueError as error:
            result = {"status": "failed", "error": str(error)}
        except Exception:
            logger.exception("Erro ao processar resposta de convite de fundação.")
            result = {"status": "failed", "error": "Erro interno ao processar a fundação."}

        messages = {
            "unavailable": "Esse convite não está mais disponível.",
            "expired": "O prazo desse convite expirou. A fundação foi encerrada.",
            "already_responded": "Esse convite já foi respondido ou não pertence a você.",
            "already_in_guild": "Você já pertence a uma guilda neste servidor e não pode participar desta fundação.",
            "one_accepted": "✅ Convite aceito! Falta a confirmação do outro fundador.",
            "declined": "Convite recusado. A fundação foi cancelada.",
            "completed": "🏛️ A fundação foi concluída! A nova Guilda do Caos já existe.",
            "failed": f"Não foi possível processar a resposta: {result.get('error', 'erro desconhecido')}",
        }
        response = messages.get(result["status"], "Não foi possível processar esse convite.")
        try:
            if interaction.response.is_done():
                await interaction.followup.send(response, ephemeral=True)
            elif interaction.message is not None:
                # Clique em botão: atualiza a própria mensagem e remove os componentes.
                await interaction.response.edit_message(content=response, embed=None, view=None)
            else:
                # Comando slash /guilda aceitar: responde normalmente.
                await interaction.response.send_message(response, ephemeral=True)
        except discord.HTTPException:
            try:
                await interaction.followup.send(response, ephemeral=True)
            except discord.HTTPException:
                pass

        if result["status"] in {"one_accepted", "declined", "completed", "expired", "failed"}:
            leader_id = result.get("leader_id")
            if leader_id:
                if result["status"] == "one_accepted":
                    notice = (
                        f"✅ Um dos convidados aceitou a fundação de "
                        f"**{result.get('name', 'sua guilda')} [{result.get('tag', '')}]**. "
                        f"Confirmações: {result.get('accepted_count', 1)}/2."
                    )
                elif result["status"] == "declined":
                    notice = f"❌ Um convidado recusou a fundação de **{result.get('name')} [{result.get('tag')}]**. A solicitação foi cancelada."
                elif result["status"] == "completed":
                    notice = (
                        f"🏛️ Sua guilda **{result['name']} [{result['tag']}]** foi fundada!\n"
                        f"Os 500 Fragmentos do Caos foram debitados. ID da guilda: {result['guild_id']}."
                    )
                elif result["status"] == "expired":
                    notice = "⌛ O prazo de 24 horas para a fundação expirou. Nenhum Fragmento foi cobrado."
                else:
                    notice = f"⚠️ A fundação não foi concluída: {result.get('error', 'verifique os requisitos')}. Nenhum Fragmento foi cobrado."
                await self.notify_user(leader_id, notice)

    # ---------------------------------------------------------
    # JORNADA DO CAOS: XP
    # ---------------------------------------------------------

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None or not message.content:
            return
        if message.content.startswith("/"):
            return
        content = " ".join(message.content.lower().split())
        if len(content) < 8 or sum(character.isalnum() for character in content) < 6:
            return
        await self.award_message_xp(message)

    async def award_message_xp(self, message: discord.Message) -> None:
        guild_id, user_id, channel_id = message.guild.id, message.author.id, message.channel.id
        now = time.time()
        today = datetime.now(BRAZIL_TZ).date().isoformat()
        content_hash = hashlib.sha256(
            " ".join(message.content.lower().split()).encode("utf-8")
        ).hexdigest()
        # Filtro rápido em memória: cooldown e conteúdo repetido
        # nem chegam ao banco.
        cache_key = (guild_id, user_id)
        last_cached = self._xp_last_award.get(cache_key)
        if last_cached is not None and now - last_cached < XP_COOLDOWN:
            return
        if content_hash in self._xp_recent_hashes.get(cache_key, []):
            return
        db = self.bot.db
        pending_rank_up: dict | None = None
        async with db.lock:
            try:
                await db.connection.execute("BEGIN IMMEDIATE")
                if guild_id not in self._xp_channels:
                    cursor = await db.connection.execute(
                        "SELECT channel_id, enabled FROM xp_channels WHERE guild_id = ?",
                        (guild_id,),
                    )
                    rows = await cursor.fetchall()
                    # None = nenhum canal configurado (XP liberado em todos).
                    # Com canais cadastrados, só os habilitados ganham XP
                    # (mesma semântica de antes, inclusive todos desativados).
                    self._xp_channels[guild_id] = (
                        {row["channel_id"] for row in rows if row["enabled"]}
                        if rows else None
                    )
                allowed_channels = self._xp_channels[guild_id]
                if allowed_channels is not None and channel_id not in allowed_channels:
                    await db.connection.rollback()
                    return
                cursor = await db.connection.execute(
                    """SELECT last_award_at, daily_date, daily_xp, recent_hashes
                       FROM xp_message_activity WHERE guild_id = ? AND user_id = ?""",
                    (guild_id, user_id),
                )
                activity = await cursor.fetchone()
                last_award = activity["last_award_at"] if activity else 0
                daily_date = activity["daily_date"] if activity else today
                daily_xp = activity["daily_xp"] if activity else 0
                try:
                    recent_hashes = json.loads(activity["recent_hashes"]) if activity else []
                except (TypeError, json.JSONDecodeError):
                    recent_hashes = []
                if daily_date != today:
                    daily_date, daily_xp = today, 0
                # Alimenta os caches com o estado real do banco.
                self._xp_last_award[cache_key] = last_award
                self._xp_recent_hashes[cache_key] = list(recent_hashes)
                if now - last_award < XP_COOLDOWN or content_hash in recent_hashes or daily_xp >= XP_DAILY_LIMIT:
                    await db.connection.rollback()
                    return
                amount = min(random.randint(XP_MIN, XP_MAX), XP_DAILY_LIMIT - daily_xp)
                if amount <= 0:
                    await db.connection.rollback()
                    return
                await db.connection.execute(
                    "INSERT OR IGNORE INTO member_xp (guild_id, user_id, xp, level) VALUES (?, ?, 0, 1)",
                    (guild_id, user_id),
                )
                await db.connection.execute(
                    "UPDATE member_xp SET xp = xp + ? WHERE guild_id = ? AND user_id = ?",
                    (amount, guild_id, user_id),
                )
                cursor = await db.connection.execute(
                    "SELECT xp FROM member_xp WHERE guild_id = ? AND user_id = ?",
                    (guild_id, user_id),
                )
                new_total = (await cursor.fetchone())["xp"]
                new_level = calculate_level(new_total)
                await db.connection.execute(
                    "UPDATE member_xp SET level = ? WHERE guild_id = ? AND user_id = ?",
                    (new_level, guild_id, user_id),
                )
                recent_hashes = (recent_hashes + [content_hash])[-5:]
                await db.connection.execute(
                    """INSERT INTO xp_message_activity
                       (guild_id, user_id, last_award_at, daily_date, daily_xp, recent_hashes)
                       VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(guild_id, user_id) DO UPDATE SET
                       last_award_at=excluded.last_award_at, daily_date=excluded.daily_date,
                       daily_xp=excluded.daily_xp, recent_hashes=excluded.recent_hashes""",
                    (guild_id, user_id, now, today, daily_xp + amount, json.dumps(recent_hashes)),
                )
                await db.connection.execute(
                    "INSERT INTO xp_transactions (guild_id, user_id, amount, source) VALUES (?, ?, ?, 'message')",
                    (guild_id, user_id, amount),
                )
                await db.connection.commit()
                self._xp_last_award[cache_key] = now
                self._xp_recent_hashes[cache_key] = list(recent_hashes)
                pending_rank_up = rank_change(
                    calculate_level(new_total - amount), new_level
                )
            except Exception:
                await db.connection.rollback()
                logger.exception("Erro ao conceder XP por mensagem.")
        # Aviso fora da trava do banco: uma chamada HTTP lenta não
        # segura mais as outras operações.
        if pending_rank_up is not None:
            await self.notify_rank_up(message, pending_rank_up)

    async def notify_rank_up(
        self, message: discord.Message, rank_up: dict
    ) -> None:
        """Avisa só a troca de patente; grande acontecimento fica."""
        embed = discord.Embed(
            title="✨ Nova patente na Jornada do Caos!",
            description=(
                f"{message.author.mention} alcançou o "
                f"**nível {rank_up['level']}** e agora é "
                f"**{rank_up['rank']}**!"
            ),
            color=discord.Color.gold(),
        )
        try:
            await message.channel.send(embed=embed)
        except Exception:
            logger.warning(
                "Não foi possível enviar aviso de patente.",
                exc_info=True,
            )

    @app_commands.command(name="perfil", description="Consulte seu progresso na Jornada do Caos.")
    @app_commands.guild_only()
    async def perfil(self, interaction: discord.Interaction, membro: discord.Member | None = None):
        member = membro or interaction.user
        row = await self.bot.db.fetch_one(
            "SELECT xp FROM member_xp WHERE guild_id = ? AND user_id = ?",
            (interaction.guild_id, member.id),
        )
        total_xp = row["xp"] if row else 0
        level, current_xp, required_xp = xp_progress(total_xp)
        balance = await self.bot.db.get_fragment_balance(interaction.guild_id, member.id)
        if required_xp:
            progress = current_xp / required_xp
            progress_text = f"{current_xp} / {required_xp} XP"
        else:
            progress, progress_text = 1, "Nível máximo alcançado"
        filled = int(progress * 10)
        embed = discord.Embed(title=f"Jornada de {member.display_name}", color=discord.Color.dark_green())
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="Patente", value=get_rank_name(level), inline=True)
        embed.add_field(name="Nível", value=f"{level}/{MAX_LEVEL}", inline=True)
        embed.add_field(name="Fragmentos do Caos", value=f"💠 {balance:,}".replace(",", "."), inline=True)
        embed.add_field(name="Progresso", value=f"{'🟩' * filled}{'⬛' * (10-filled)}\n{progress_text}", inline=False)
        embed.add_field(name="XP total", value=f"{total_xp:,}".replace(",", "."), inline=True)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="ranking", description="Veja os maiores níveis da Jornada do Caos.")
    @app_commands.guild_only()
    async def ranking(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetch_all(
            "SELECT user_id, xp, level FROM member_xp WHERE guild_id = ? ORDER BY xp DESC LIMIT 10",
            (interaction.guild_id,),
        )
        if not rows:
            await interaction.response.send_message("Ainda não há registros na Jornada do Caos.", ephemeral=True)
            return
        lines = []
        for position, row in enumerate(rows, start=1):
            member = interaction.guild.get_member(row["user_id"])
            name = member.display_name if member else f"Usuário {row['user_id']}"
            lines.append(f"**{position}.** {name} • Nível {row['level']} • {row['xp']:,} XP".replace(",", "."))
        embed = discord.Embed(title="🏆 Ranking da Jornada do Caos", description="\n".join(lines), color=discord.Color.gold())
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="carteira", description="Consulte seus Fragmentos do Caos.")
    @app_commands.guild_only()
    async def carteira(self, interaction: discord.Interaction, membro: discord.Member | None = None):
        member = membro or interaction.user
        balance = await self.bot.db.get_fragment_balance(interaction.guild_id, member.id)
        embed = discord.Embed(
            title=f"💠 Carteira de {member.display_name}",
            description=f"Saldo disponível: **{balance:,} Fragmentos do Caos**".replace(",", "."),
            color=discord.Color.teal(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="xp_canal", description="Ative ou desative o ganho de XP em um canal.")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def xp_canal(self, interaction: discord.Interaction, canal: discord.TextChannel, ativo: bool):
        await self.bot.db.execute(
            """INSERT INTO xp_channels (guild_id, channel_id, enabled) VALUES (?, ?, ?)
               ON CONFLICT(guild_id, channel_id) DO UPDATE SET enabled = excluded.enabled""",
            (interaction.guild_id, canal.id, int(ativo)),
        )
        self._xp_channels.pop(interaction.guild_id, None)
        status = "habilitado" if ativo else "desabilitado"
        await interaction.response.send_message(f"O ganho de XP foi **{status}** em {canal.mention}.", ephemeral=True)

    # ---------------------------------------------------------
    # GUILDAS DO CAOS
    # ---------------------------------------------------------

    @guilda.command(name="fundar", description="Inicie a fundação de uma Guilda do Caos.")
    @app_commands.guild_only()
    async def guilda_fundar(
        self, interaction: discord.Interaction,
        nome: app_commands.Range[str, 1, 32],
        sigla: app_commands.Range[str, 1, 5],
        fundador_2: discord.Member,
        fundador_3: discord.Member,
        descricao: app_commands.Range[str, 1, 200] = "Uma nova Guilda do Caos.",
    ):
        leader = interaction.user
        server_id = interaction.guild_id
        if fundador_2.bot or fundador_3.bot:
            await interaction.response.send_message("Bots não podem participar da fundação.", ephemeral=True)
            return
        if len({leader.id, fundador_2.id, fundador_3.id}) != 3:
            await interaction.response.send_message("A fundação exige três pessoas diferentes.", ephemeral=True)
            return
        xp_row = await self.bot.db.fetch_one(
            "SELECT xp FROM member_xp WHERE guild_id = ? AND user_id = ?", (server_id, leader.id)
        )
        level = calculate_level(xp_row["xp"] if xp_row else 0)
        if level < GUILD_CREATION_LEVEL:
            await interaction.response.send_message(
                f"Você precisa alcançar o nível **{GUILD_CREATION_LEVEL}** para fundar uma guilda.\n"
                f"Seu nível atual: **{level}**.\n"
                f"Também serão necessários **{GUILD_CREATION_COST} Fragmentos do Caos** e **3 fundadores** (você + 2 convidados).",
                ephemeral=True,
            )
            return
        balance = await self.bot.db.get_fragment_balance(server_id, leader.id)
        if balance < GUILD_CREATION_COST:
            await interaction.response.send_message(
                f"A fundação exige **{GUILD_CREATION_COST} Fragmentos do Caos**. Você possui **{balance}**.\n"
                "O valor só será descontado quando os dois convidados aceitarem.", ephemeral=True
            )
            return
        for member in (leader, fundador_2, fundador_3):
            existing = await self.bot.db.fetch_one(
                "SELECT user_id FROM guild_members WHERE server_id = ? AND user_id = ?",
                (server_id, member.id),
            )
            if existing:
                await interaction.response.send_message(f"{member.mention} já pertence a uma guilda neste servidor.", ephemeral=True)
                return
        pending = await self.bot.db.fetch_one(
            "SELECT id FROM guild_foundations WHERE server_id = ? AND leader_id = ? AND status = 'pending'",
            (server_id, leader.id),
        )
        if pending:
            await interaction.response.send_message("Você já possui uma fundação aguardando confirmações.", ephemeral=True)
            return
        expires_at = (datetime.now(timezone.utc) + timedelta(hours=GUILD_FOUNDATION_HOURS)).isoformat()
        db = self.bot.db
        async with db.lock:
            try:
                await db.connection.execute("BEGIN IMMEDIATE")
                cursor = await db.connection.execute(
                    """INSERT INTO guild_foundations
                       (server_id, leader_id, name, tag, description, expires_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (server_id, leader.id, nome.strip(), sigla.strip().upper(), descricao, expires_at),
                )
                foundation_id = cursor.lastrowid
                await db.connection.executemany(
                    "INSERT INTO guild_foundation_invites (foundation_id, invited_user_id) VALUES (?, ?)",
                    [(foundation_id, fundador_2.id), (foundation_id, fundador_3.id)],
                )
                await db.connection.commit()
            except Exception:
                await db.connection.rollback()
                logger.exception("Erro ao iniciar fundação de guilda.")
                await interaction.response.send_message(
                    "Não foi possível iniciar a fundação. Verifique se o nome ou a sigla já estão em uso.", ephemeral=True
                )
                return

        invites = await self.bot.db.fetch_all(
            "SELECT id AS invite_id, foundation_id, invited_user_id FROM guild_foundation_invites WHERE foundation_id = ?",
            (foundation_id,),
        )
        results = []
        for invite in invites:
            sent = await self.send_foundation_invite_dm(invite)
            results.append((invite["invited_user_id"], sent))
            self.bot.add_view(FoundationInviteView(self, foundation_id, invite["invite_id"]))
        delivered = sum(1 for _, sent in results if sent)
        failed_mentions = [f"<@{user_id}>" for user_id, sent in results if not sent]
        message = (
            f"🏛️ **Fundação iniciada!**\nGuilda: **{nome} [{sigla.upper()}]**\n"
            f"Fundador: {leader.mention}\n"
            f"Convites enviados por DM: **{delivered}/2**.\n"
            "Os dois convidados precisam aceitar em até 24 horas. "
            "Os 500 Fragmentos só serão cobrados após as duas aceitações."
        )
        if failed_mentions:
            message += "\nNão consegui enviar DM para: " + ", ".join(failed_mentions) + ". Eles podem consultar `/guilda convites`."
        await interaction.response.send_message(message, ephemeral=True)

    @guilda.command(name="convites", description="Veja seus convites de fundação pendentes.")
    @app_commands.guild_only()
    async def guilda_convites(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetch_all(
            """SELECT i.id AS invite_id, i.foundation_id, f.name, f.tag, f.leader_id,
                      f.expires_at, f.server_id
               FROM guild_foundation_invites i
               INNER JOIN guild_foundations f ON f.id = i.foundation_id
               WHERE i.invited_user_id = ? AND i.status = 'pending'
                 AND f.server_id = ? AND f.status = 'pending'
               ORDER BY f.created_at DESC""",
            (interaction.user.id, interaction.guild_id),
        )
        if not rows:
            await interaction.response.send_message("Você não possui convites de fundação pendentes.", ephemeral=True)
            return
        for row in rows:
            expires = datetime.fromisoformat(row["expires_at"])
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= expires:
                await self.bot.db.execute("UPDATE guild_foundations SET status = 'expired' WHERE id = ? AND status = 'pending'", (row["foundation_id"],))
        # Reconsulta após marcar eventuais convites expirados.
        rows = await self.bot.db.fetch_all(
            """SELECT i.id AS invite_id, i.foundation_id, f.name, f.tag, f.leader_id, f.expires_at
               FROM guild_foundation_invites i JOIN guild_foundations f ON f.id = i.foundation_id
               WHERE i.invited_user_id = ? AND i.status = 'pending' AND f.server_id = ? AND f.status = 'pending'""",
            (interaction.user.id, interaction.guild_id),
        )
        if not rows:
            await interaction.response.send_message("Seus convites pendentes expiraram.", ephemeral=True)
            return
        # Mensagem com botões para cada convite, mesmo quando a DM foi bloqueada.
        await interaction.response.send_message("**Seus convites de fundação:**", ephemeral=True)
        for row in rows:
            leader = interaction.guild.get_member(row["leader_id"])
            leader_mention = leader.mention if leader else f"<@{row['leader_id']}>"
            expires_at = datetime.fromisoformat(row["expires_at"])
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            embed = discord.Embed(
                title=f"🏛️ {row['name']} [{row['tag']}]",
                description=f"Fundador: {leader_mention}\nPrazo: <t:{int(expires_at.timestamp())}:R>",
                color=discord.Color.dark_gold(),
            )
            await interaction.followup.send(
                embed=embed,
                view=FoundationInviteView(self, row["foundation_id"], row["invite_id"]),
                ephemeral=True,
            )

    @guilda.command(name="aceitar", description="Aceite um convite de fundação pelo ID (alternativa aos botões).")
    @app_commands.guild_only()
    async def guilda_aceitar(self, interaction: discord.Interaction, id_fundacao: int):
        row = await self.bot.db.fetch_one(
            """SELECT id FROM guild_foundation_invites
               WHERE foundation_id = ? AND invited_user_id = ? AND status = 'pending'""",
            (id_fundacao, interaction.user.id),
        )
        if not row:
            await interaction.response.send_message("Você não possui convite pendente para essa fundação.", ephemeral=True)
            return
        await self.handle_foundation_response(interaction, id_fundacao, row["id"], "accepted")

    @guilda.command(name="perfil", description="Consulte os dados da sua guilda.")
    @app_commands.guild_only()
    async def guilda_perfil(self, interaction: discord.Interaction):
        row = await self.bot.db.fetch_one(
            """SELECT g.*, gm.role FROM guild_members gm
               INNER JOIN guilds g ON g.id = gm.guild_id
               WHERE gm.server_id = ? AND gm.user_id = ? AND g.is_active = 1""",
            (interaction.guild_id, interaction.user.id),
        )
        if not row:
            await interaction.response.send_message("Você ainda não pertence a uma Guilda do Caos.", ephemeral=True)
            return
        members = await self.bot.db.fetch_one("SELECT COUNT(*) AS total FROM guild_members WHERE guild_id = ?", (row["id"],))
        embed = discord.Embed(title=f"🏛️ {row['name']} [{row['tag']}]", description=row["description"] or "Uma guilda sem descrição.", color=discord.Color.dark_gold())
        embed.add_field(name="Líder", value=f"<@{row['leader_id']}>", inline=True)
        embed.add_field(name="Sua função", value=row["role"].capitalize(), inline=True)
        embed.add_field(name="Integrantes", value=f"{members['total']}/{row['max_members']}", inline=True)
        embed.add_field(name="Tesouro coletivo", value=f"💠 {row['treasury']:,}".replace(",", "."), inline=True)
        await interaction.response.send_message(embed=embed)

    @guilda.command(name="membros", description="Veja os integrantes da sua guilda.")
    @app_commands.guild_only()
    async def guilda_membros(self, interaction: discord.Interaction):
        membership = await self.bot.db.fetch_one(
            "SELECT guild_id FROM guild_members WHERE server_id = ? AND user_id = ?",
            (interaction.guild_id, interaction.user.id),
        )
        if not membership:
            await interaction.response.send_message("Você não pertence a uma guilda.", ephemeral=True)
            return
        rows = await self.bot.db.fetch_all(
            """SELECT user_id, role, joined_at, contributed_total FROM guild_members
               WHERE guild_id = ? ORDER BY CASE role WHEN 'leader' THEN 1 WHEN 'officer' THEN 2 ELSE 3 END, joined_at ASC""",
            (membership["guild_id"],),
        )
        lines = []
        for row in rows:
            member = interaction.guild.get_member(row["user_id"])
            name = member.mention if member else f"`{row['user_id']}`"
            lines.append(f"{name} • **{row['role'].capitalize()}** • Contribuições: {row['contributed_total']:,}".replace(",", "."))
        await interaction.response.send_message("**Integrantes da guilda:**\n" + "\n".join(lines), ephemeral=True)

    @guilda.command(name="contribuir", description="Deposite Fragmentos do Caos no tesouro da guilda.")
    @app_commands.guild_only()
    async def guilda_contribuir(self, interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 1000000]):
        db = self.bot.db
        server_id, user_id = interaction.guild_id, interaction.user.id
        async with db.lock:
            try:
                await db.connection.execute("BEGIN IMMEDIATE")
                cursor = await db.connection.execute(
                    "SELECT guild_id FROM guild_members WHERE server_id = ? AND user_id = ?", (server_id, user_id)
                )
                membership = await cursor.fetchone()
                if not membership:
                    await db.connection.rollback()
                    await interaction.response.send_message("Você precisa pertencer a uma guilda para contribuir.", ephemeral=True)
                    return
                cursor = await db.connection.execute(
                    """UPDATE fragment_wallets SET balance = balance - ?
                       WHERE server_id = ? AND user_id = ? AND balance >= ?""",
                    (quantidade, server_id, user_id, quantidade),
                )
                if cursor.rowcount == 0:
                    await db.connection.rollback()
                    await interaction.response.send_message("Saldo insuficiente para essa contribuição.", ephemeral=True)
                    return
                await db.connection.execute("UPDATE guilds SET treasury = treasury + ? WHERE id = ?", (quantidade, membership["guild_id"]))
                await db.connection.execute(
                    "UPDATE guild_members SET contributed_total = contributed_total + ? WHERE guild_id = ? AND user_id = ?",
                    (quantidade, membership["guild_id"], user_id),
                )
                await db.connection.execute(
                    """INSERT INTO fragment_transactions (server_id, user_id, amount, transaction_type, description)
                       VALUES (?, ?, ?, 'guild_contribution', ?)""",
                    (server_id, user_id, -quantidade, "Contribuição para o tesouro da guilda"),
                )
                await db.connection.execute(
                    """INSERT INTO guild_transactions (guild_id, actor_id, amount, transaction_type, description)
                       VALUES (?, ?, ?, 'contribution', ?)""",
                    (membership["guild_id"], user_id, quantidade, "Contribuição de integrante"),
                )
                await db.connection.commit()
            except Exception:
                await db.connection.rollback()
                logger.exception("Erro ao processar contribuição.")
                await interaction.response.send_message("Ocorreu um erro ao processar sua contribuição.", ephemeral=True)
                return
        await interaction.response.send_message(
            f"💠 Você contribuiu com **{quantidade:,} Fragmentos do Caos** para o tesouro da guilda!".replace(",", "."),
            ephemeral=True,
        )

    @guilda.command(name="sair", description="Saia da sua guilda atual.")
    @app_commands.guild_only()
    async def guilda_sair(self, interaction: discord.Interaction):
        membership = await self.bot.db.fetch_one(
            "SELECT guild_id, role FROM guild_members WHERE server_id = ? AND user_id = ?",
            (interaction.guild_id, interaction.user.id),
        )
        if not membership:
            await interaction.response.send_message("Você não pertence a uma guilda.", ephemeral=True)
            return
        if membership["role"] == "leader":
            await interaction.response.send_message(
                "O líder não pode sair enquanto a guilda existir. A transferência de liderança será implementada em uma etapa futura.",
                ephemeral=True,
            )
            return
        await self.bot.db.execute(
            "DELETE FROM guild_members WHERE guild_id = ? AND user_id = ?",
            (membership["guild_id"], interaction.user.id),
        )
        await interaction.response.send_message("Você saiu da sua guilda.", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CommunityManager(bot))
