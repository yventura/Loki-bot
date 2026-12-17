
import logging
import os
import re
import sqlite3
import time

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

logger = logging.getLogger(__name__)

TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TWITCH_API_URL = "https://api.twitch.tv/helix"


class TwitchAPI:
    """Cliente responsável pela autenticação e consultas à Twitch."""

    def __init__(self):
        self.client_id = os.getenv("TWITCH_CLIENT_ID", "").strip()
        self.client_secret = os.getenv("TWITCH_CLIENT_SECRET", "").strip()
        self.access_token = None
        self.token_expires_at = 0
        self._session: aiohttp.ClientSession | None = None

    def _get_session(self) -> aiohttp.ClientSession:
        # Sessão única reaproveitada: evita handshake TLS novo
        # a cada consulta à Twitch.
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=15)
            self._session = aiohttp.ClientSession(
                timeout=timeout, trust_env=True
            )
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    @property
    def configured(self):
        return bool(self.client_id and self.client_secret)

    async def get_token(self):
        if not self.configured:
            raise RuntimeError(
                "TWITCH_CLIENT_ID e TWITCH_CLIENT_SECRET não configurados."
            )

        if self.access_token and time.time() < self.token_expires_at - 60:
            return self.access_token

        session = self._get_session()
        async with session.post(
            TWITCH_TOKEN_URL,
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
            },
        ) as response:

            if response.status != 200:
                raise RuntimeError(
                    f"Falha na autenticação Twitch: HTTP {response.status}"
                )

            data = await response.json()

        self.access_token = data["access_token"]
        self.token_expires_at = time.time() + data["expires_in"]

        return self.access_token

    async def request(self, endpoint, params=None):
        token = await self.get_token()

        headers = {
            "Client-Id": self.client_id,
            "Authorization": f"Bearer {token}",
        }

        session = self._get_session()
        async with session.get(
            f"{TWITCH_API_URL}/{endpoint}",
            headers=headers,
            params=params,
        ) as response:

            if response.status == 401:
                self.access_token = None
                raise RuntimeError(
                    "Token Twitch inválido ou expirado."
                )

            if response.status != 200:
                raise RuntimeError(
                    f"Erro na API Twitch: HTTP {response.status}"
                )

            return await response.json()

    async def get_user(self, username):
        data = await self.request(
            "users",
            params={"login": username},
        )

        users = data.get("data", [])
        return users[0] if users else None

    async def get_stream(self, username):
        data = await self.request(
            "streams",
            params={"user_login": username},
        )

        streams = data.get("data", [])
        return streams[0] if streams else None

    async def get_streams(self, logins):
        """Consulta vários streamers de uma vez (batch da Helix).

        Deduplica os logins (case-insensitive) e fatia em lotes de
        100 — o máximo de ``user_login`` por requisição. As
        requisições são sequenciais. Retorna
        ``{login_lower: stream}`` só com quem está ao vivo; login
        ausente no resultado = offline (inclui login inválido ou
        renomeado, mesma semântica do ``get_stream`` individual).

        Se um lote falhar, a exceção propaga: quem chama decide o
        que fazer (o monitor pula o lote sem tratar como offline).
        """
        unique = []
        seen = set()
        for login in logins:
            normalized = login.lower()
            if normalized not in seen:
                seen.add(normalized)
                unique.append(normalized)

        streams = {}
        for start in range(0, len(unique), 100):
            batch = unique[start:start + 100]
            # Lista de tuplas: dict com lista NÃO codifica chaves
            # repetidas no aiohttp/yarl. "first=100" é indispensável:
            # sem ele a Helix devolve no máximo 20 streams e o resto
            # pareceria offline.
            params = [("user_login", login) for login in batch]
            params.append(("first", 100))
            data = await self.request("streams", params=params)
            for stream in data.get("data", []):
                streams[stream["user_login"].lower()] = stream

        return streams


class LiveManager(commands.Cog):

    live = app_commands.Group(
        name="live",
        description="Gerenciamento de transmissões ao vivo."
    )

    def __init__(self, bot):
        self.bot = bot
        self.twitch = TwitchAPI()

        self.check_interval = max(
            30,
            int(os.getenv("LIVE_CHECK_INTERVAL", "60"))
        )

    async def cog_load(self):
        # Tabelas (tracked_streamers/guild_settings) já criadas por
        # bot.db.initialize() antes do carregamento dos cogs; todas
        # as consultas usam a conexão compartilhada bot.db.
        self.monitor_lives.change_interval(
            seconds=self.check_interval
        )
        self.monitor_lives.start()

    async def cog_unload(self):
        self.monitor_lives.cancel()
        await self.twitch.close()

    async def get_default_settings(self, guild_id):
        return await self.bot.db.fetch_one(
            """
            SELECT live_alert_channel_id, live_alert_role_id
            FROM guild_settings
            WHERE guild_id = ?
            """,
            (guild_id,)
        )

    # =====================================================
    # AUTOCOMPLETE DE STREAMERS
    # =====================================================

    async def streamer_autocomplete(self, interaction, current):
        """Sugere streamers cadastrados no servidor atual."""

        if not interaction.guild_id:
            return []

        search = f"%{current.strip()}%"

        try:
            streamers = await self.bot.db.fetch_all(
                """
                SELECT username, display_name, enabled
                FROM tracked_streamers
                WHERE guild_id = ?
                AND platform = 'twitch'
                AND (
                    username LIKE ?
                    OR COALESCE(display_name, '') LIKE ?
                )
                ORDER BY enabled DESC, username ASC
                LIMIT 25
                """,
                (
                    interaction.guild_id,
                    search,
                    search
                )
            )

            return [
                app_commands.Choice(
                    name=(
                        f"{streamer['display_name'] or streamer['username']} "
                        f"(@{streamer['username']}) "
                        f"[{'Ativo' if streamer['enabled'] else 'Desativado'}]"
                    )[:100],
                    value=streamer["username"]
                )
                for streamer in streamers
            ]

        except Exception:
            logger.exception("Erro ao carregar autocomplete de streamers.")
            return []

    # =====================================================
    # ADICIONAR STREAMER
    # =====================================================

    @live.command(
        name="adicionar",
        description="Adicionar streamer da Twitch."
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(
        usuario="Nome de usuário da Twitch.",
        canal="Canal que receberá os alertas. Opcional.",
        cargo="Cargo mencionado no alerta. Opcional."
    )
    async def adicionar(
        self,
        interaction: discord.Interaction,
        usuario: str,
        canal: discord.TextChannel = None,
        cargo: discord.Role = None
    ):
        await interaction.response.defer(ephemeral=True)

        username = usuario.strip().lower()

        if not re.fullmatch(r"[a-z0-9_]{1,25}", username):
            await interaction.followup.send(
                "Nome de usuário da Twitch inválido.",
                ephemeral=True
            )
            return

        if not self.twitch.configured:
            await interaction.followup.send(
                "As credenciais da Twitch não foram configuradas no .env.",
                ephemeral=True
            )
            return

        try:
            user = await self.twitch.get_user(username)

        except Exception:
            logger.exception("Erro ao consultar usuário Twitch.")

            await interaction.followup.send(
                "Não consegui consultar a Twitch. Verifique as credenciais.",
                ephemeral=True
            )
            return

        if not user:
            await interaction.followup.send(
                f"Não encontrei o usuário `{username}` na Twitch.",
                ephemeral=True
            )
            return

        try:
            await self.bot.db.execute(
                """
                INSERT INTO tracked_streamers (
                    guild_id,
                    platform,
                    username,
                    display_name,
                    alert_channel_id,
                    alert_role_id,
                    enabled,
                    last_live_id
                )
                VALUES (?, 'twitch', ?, ?, ?, ?, 1, NULL)
                """,
                (
                    interaction.guild_id,
                    username,
                    user["display_name"],
                    canal.id if canal else None,
                    cargo.id if cargo else None,
                )
            )

        except sqlite3.IntegrityError:
            await interaction.followup.send(
                "Esse streamer já está cadastrado neste servidor.",
                ephemeral=True
            )
            return

        await interaction.followup.send(
            f"Streamer **{user['display_name']}** adicionado ao monitoramento!",
            ephemeral=True
        )

    # =====================================================
    # REMOVER STREAMER
    # =====================================================

    @live.command(
        name="remover",
        description="Remover streamer monitorado."
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def remover(
        self,
        interaction: discord.Interaction,
        usuario: str
    ):
        await interaction.response.defer(ephemeral=True)

        username = usuario.strip().lower()

        removed = await self.bot.db.execute(
            """
            DELETE FROM tracked_streamers
            WHERE guild_id = ?
            AND platform = 'twitch'
            AND username = ?
            """,
            (interaction.guild_id, username)
        )

        if removed:
            message = f"`{username}` removido do monitoramento."
        else:
            message = f"`{username}` não estava cadastrado."

        await interaction.followup.send(
            message,
            ephemeral=True
        )

    @remover.autocomplete("usuario")
    async def remover_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str
    ):
        return await self.streamer_autocomplete(
            interaction,
            current
        )

    # =====================================================
    # LISTAR STREAMERS
    # =====================================================

    @live.command(
        name="listar",
        description="Listar streamers monitorados."
    )
    @app_commands.guild_only()
    async def listar(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        streamers = await self.bot.db.fetch_all(
            """
            SELECT username, display_name, enabled
            FROM tracked_streamers
            WHERE guild_id = ?
            AND platform = 'twitch'
            ORDER BY username
            """,
            (interaction.guild_id,)
        )

        if not streamers:
            await interaction.followup.send(
                "Nenhum streamer cadastrado.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Streamers monitorados",
            color=discord.Color.purple()
        )

        for streamer in streamers:
            status = "Ativo" if streamer["enabled"] else "Desativado"

            embed.add_field(
                name=streamer["display_name"] or streamer["username"],
                value=(
                    f"Twitch: `{streamer['username']}`\n"
                    f"Status: {status}"
                ),
                inline=False
            )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True
        )

    # =====================================================
    # CONFIGURAR ALERTAS
    # =====================================================

    @live.command(
        name="configurar",
        description="Definir o canal e cargo padrão dos alertas."
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def configurar(
        self,
        interaction: discord.Interaction,
        canal: discord.TextChannel,
        cargo: discord.Role = None
    ):
        await interaction.response.defer(ephemeral=True)

        await self.bot.db.execute(
            """
            INSERT INTO guild_settings (
                guild_id,
                live_alert_channel_id,
                live_alert_role_id
            )
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                live_alert_channel_id = excluded.live_alert_channel_id,
                live_alert_role_id = excluded.live_alert_role_id
            """,
            (
                interaction.guild_id,
                canal.id,
                cargo.id if cargo else None
            )
        )

        await interaction.followup.send(
            f"Alertas configurados para {canal.mention}.",
            ephemeral=True
        )

    # =====================================================
    # TESTAR NOTIFICAÇÃO
    # =====================================================

    @live.command(
        name="testar",
        description="Enviar uma notificação de teste."
    )
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def testar(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        settings = await self.get_default_settings(
            interaction.guild_id
        )

        if not settings or not settings["live_alert_channel_id"]:
            await interaction.followup.send(
                "Configure primeiro o canal com `/live configurar`.",
                ephemeral=True
            )
            return

        channel = interaction.guild.get_channel(
            settings["live_alert_channel_id"]
        )

        if not channel:
            await interaction.followup.send(
                "Não consegui encontrar o canal configurado.",
                ephemeral=True
            )
            return

        role_id = settings["live_alert_role_id"]
        mention = f"<@&{role_id}> " if role_id else ""

        try:
            await channel.send(
                f"{mention}🔴 **Notificação de teste do Loki Bot!**\n"
                "O sistema de alertas está funcionando.",
                allowed_mentions=discord.AllowedMentions(
                    roles=True,
                    everyone=False,
                    users=False
                )
            )

        except discord.Forbidden:
            await interaction.followup.send(
                "Não tenho permissão para enviar mensagens nesse canal.",
                ephemeral=True
            )
            return

        except discord.HTTPException:
            logger.exception("Erro ao enviar notificação de teste.")

            await interaction.followup.send(
                "O Discord não conseguiu receber a notificação.",
                ephemeral=True
            )
            return

        await interaction.followup.send(
            "Notificação de teste enviada!",
            ephemeral=True
        )

    # =====================================================
    # VERIFICAR STREAMER ONLINE / OFFLINE
    # =====================================================

    @live.command(
        name="verificar",
        description="Consultar se um streamer está ao vivo na Twitch."
    )
    @app_commands.describe(
        usuario="Nome de usuário da Twitch."
    )
    async def verificar(
        self,
        interaction: discord.Interaction,
        usuario: str
    ):
        await interaction.response.defer(ephemeral=True)

        username = usuario.strip().lower()

        if not re.fullmatch(r"[a-z0-9_]{1,25}", username):
            await interaction.followup.send(
                "Nome de usuário da Twitch inválido.",
                ephemeral=True
            )
            return

        if not self.twitch.configured:
            await interaction.followup.send(
                "As credenciais da Twitch não estão configuradas no .env.",
                ephemeral=True
            )
            return

        try:
            user = await self.twitch.get_user(username)

            if not user:
                await interaction.followup.send(
                    f"Não encontrei `{username}` na Twitch.",
                    ephemeral=True
                )
                return

            stream = await self.twitch.get_stream(username)

            if not stream:
                embed = discord.Embed(
                    title=f"⚫ {user['display_name']} está OFFLINE",
                    description=(
                        f"O canal **{user['display_name']}** "
                        "não está transmitindo neste momento."
                    ),
                    url=f"https://www.twitch.tv/{username}",
                    color=discord.Color.dark_grey()
                )

                if user.get("profile_image_url"):
                    embed.set_thumbnail(
                        url=user["profile_image_url"]
                    )

                embed.set_footer(
                    text="Loki Bot • Ventura Dev"
                )

                await interaction.followup.send(
                    embed=embed,
                    ephemeral=True
                )
                return

            embed = discord.Embed(
                title=f"🔴 {stream['user_name']} está AO VIVO!",
                description=stream.get("title") or "Transmissão ao vivo",
                url=f"https://www.twitch.tv/{username}",
                color=discord.Color.purple()
            )

            embed.add_field(
                name="Jogo",
                value=stream.get("game_name") or "Não informado",
                inline=True
            )

            embed.add_field(
                name="Espectadores",
                value=str(stream.get("viewer_count", 0)),
                inline=True
            )

            embed.add_field(
                name="Início da transmissão",
                value=stream.get("started_at", "Não informado"),
                inline=False
            )

            thumbnail = stream.get("thumbnail_url")

            if thumbnail:
                thumbnail = thumbnail.replace(
                    "{width}", "640"
                ).replace(
                    "{height}", "360"
                )

                embed.set_image(url=thumbnail)

            embed.set_footer(
                text="Loki Bot • Ventura Dev"
            )

            await interaction.followup.send(
                embed=embed,
                ephemeral=True
            )

        except Exception:
            logger.exception(
                "Erro ao verificar streamer %s na Twitch.",
                username
            )

            await interaction.followup.send(
                "Não consegui consultar a Twitch agora. "
                "Verifique as credenciais e tente novamente.",
                ephemeral=True
            )

    @verificar.autocomplete("usuario")
    async def verificar_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str
    ):
        return await self.streamer_autocomplete(
            interaction,
            current
        )

    # =====================================================
    # STATUS DO MONITORAMENTO
    # =====================================================

    @live.command(
        name="status",
        description="Verificar o estado do monitoramento."
    )
    @app_commands.guild_only()
    async def status(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        row = await self.bot.db.fetch_one(
            """
            SELECT COUNT(*)
            FROM tracked_streamers
            WHERE guild_id = ?
            AND platform = 'twitch'
            AND enabled = 1
            """,
            (interaction.guild_id,)
        )

        total = row[0]

        credentials = (
            "Configuradas" if self.twitch.configured
            else "Ausentes"
        )

        embed = discord.Embed(
            title="Loki Bot | LIVE Manager",
            color=discord.Color.purple()
        )

        embed.add_field(
            name="Streamers monitorados",
            value=str(total),
            inline=True
        )

        embed.add_field(
            name="Credenciais Twitch",
            value=credentials,
            inline=True
        )

        embed.add_field(
            name="Intervalo de verificação",
            value=f"{self.check_interval} segundos",
            inline=True
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True
        )

    # =====================================================
    # MONITORAMENTO AUTOMÁTICO
    # =====================================================

    @tasks.loop(seconds=60)
    async def monitor_lives(self):
        if not self.twitch.configured:
            return

        streamers = await self.bot.db.fetch_all(
            """
            SELECT *
            FROM tracked_streamers
            WHERE platform = 'twitch'
            AND enabled = 1
            """
        )

        # Logins únicos (o mesmo streamer em várias guilds entra uma
        # vez só), consultados em lotes de 100 numa requisição cada.
        logins = []
        seen = set()
        for streamer in streamers:
            login = streamer["username"].lower()
            if login not in seen:
                seen.add(login)
                logins.append(login)

        streams = {}
        failed = set()
        for start in range(0, len(logins), 100):
            batch = logins[start:start + 100]
            try:
                streams.update(
                    await self.twitch.get_streams(batch)
                )

            except Exception:
                # Falha do lote (429/500/timeout/...) NÃO é "todo
                # mundo offline": pula o lote inteiro preservando o
                # last_live_id de todos e segue para o próximo lote.
                # Limpar last_live_id aqui causaria reanúncio em
                # massa no ciclo seguinte.
                logger.exception(
                    "Erro ao consultar lote de %d streamers na "
                    "Twitch; lote pulado neste ciclo.",
                    len(batch)
                )
                failed.update(batch)

        # Processa na ordem original das linhas; quem estava num
        # lote que falhou é pulado sem tocar no last_live_id.
        for streamer in streamers:
            login = streamer["username"].lower()
            if login in failed:
                continue

            try:
                await self.check_streamer(
                    streamer, streams.get(login)
                )

            except Exception:
                logger.exception(
                    "Erro ao monitorar streamer %s",
                    streamer["username"]
                )

    @monitor_lives.before_loop
    async def before_monitor_lives(self):
        await self.bot.wait_until_ready()

        self.monitor_lives.change_interval(
            seconds=self.check_interval
        )

    async def check_streamer(self, streamer, stream):
        # ``stream`` já vem pronto da consulta em lote do
        # monitor_lives (None = offline). Sem valor padrão de
        # propósito: esquecer o argumento não pode virar "offline"
        # e limpar o last_live_id.
        guild = self.bot.get_guild(
            streamer["guild_id"]
        )

        if not guild:
            return

        # Streamer offline: libera a próxima notificação.
        if not stream:
            if streamer["last_live_id"] is not None:
                await self.update_last_live(
                    streamer["guild_id"],
                    streamer["platform"],
                    streamer["username"],
                    None
                )
            return

        live_id = str(stream["id"])

        # Evita notificações duplicadas.
        if streamer["last_live_id"] == live_id:
            return

        settings = await self.get_default_settings(
            streamer["guild_id"]
        )

        channel_id = (
            streamer["alert_channel_id"]
            or (
                settings["live_alert_channel_id"]
                if settings else None
            )
        )

        role_id = (
            streamer["alert_role_id"]
            or (
                settings["live_alert_role_id"]
                if settings else None
            )
        )

        if not channel_id:
            logger.warning(
                "Canal de alerta não configurado para guild %s",
                streamer["guild_id"]
            )
            return

        channel = guild.get_channel(channel_id)

        if not channel:
            logger.warning(
                "Canal %s não encontrado no servidor %s.",
                channel_id,
                streamer["guild_id"]
            )
            return

        embed = discord.Embed(
            title=f"🔴 {stream['user_name']} está AO VIVO!",
            description=stream.get("title") or "Transmissão ao vivo",
            url=f"https://www.twitch.tv/{stream['user_login']}",
            color=discord.Color.purple()
        )

        embed.add_field(
            name="Jogo",
            value=stream.get("game_name") or "Não informado",
            inline=True
        )

        embed.add_field(
            name="Espectadores",
            value=str(stream.get("viewer_count", 0)),
            inline=True
        )

        thumbnail = stream.get("thumbnail_url")

        if thumbnail:
            embed.set_thumbnail(
                url=thumbnail.replace(
                    "{width}", "640"
                ).replace(
                    "{height}", "360"
                )
            )

        embed.set_footer(
            text="Loki Bot • Ventura Dev"
        )

        content = f"<@&{role_id}>" if role_id else None

        await channel.send(
            content=content,
            embed=embed,
            allowed_mentions=discord.AllowedMentions(
                roles=True,
                everyone=False,
                users=False
            )
        )

        await self.update_last_live(
            streamer["guild_id"],
            streamer["platform"],
            streamer["username"],
            live_id
        )

    async def update_last_live(
        self,
        guild_id,
        platform,
        username,
        live_id
    ):
        await self.bot.db.execute(
            """
            UPDATE tracked_streamers
            SET last_live_id = ?
            WHERE guild_id = ?
            AND platform = ?
            AND username = ?
            """,
            (
                live_id,
                guild_id,
                platform,
                username
            )
        )


async def setup(bot):
    await bot.add_cog(LiveManager(bot))
