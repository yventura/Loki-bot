
import asyncio
import logging
import os
import time
from urllib.parse import unquote, urlparse

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from config import settings
from database import Database


logger = logging.getLogger(__name__)


def _proxy_settings():
    """Usa o proxy do ambiente quando a hospedagem exige um (ex.: Loki)."""
    raw = (
        os.getenv("DISCORD_PROXY")
        or os.getenv("https_proxy")
        or os.getenv("HTTPS_PROXY")
        or ""
    )
    if not raw:
        return None, None
    parsed = urlparse(raw)
    if not parsed.hostname:
        return None, None
    proxy = f"{parsed.scheme}://{parsed.hostname}:{parsed.port or 80}"
    auth = None
    if parsed.username:
        auth = aiohttp.BasicAuth(
            unquote(parsed.username), unquote(parsed.password or "")
        )
    return proxy, auth


class LokiBot(commands.Bot):

    def __init__(self):

        intents = discord.Intents.default()

        intents.guilds = True
        intents.members = True
        intents.voice_states = True

        # Necessário para o sistema de XP e proteção contra flood.
        intents.message_content = True

        proxy, proxy_auth = _proxy_settings()
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            proxy=proxy,
            proxy_auth=proxy_auth
        )

        self.db = Database(settings.database_path)

        # Handler global de erros dos comandos slash (Fase 0.2):
        # sem ele, uma exceção num comando vira silêncio para o
        # usuário e traceback solto no log.
        self.tree.on_error = self._on_app_command_error
        self._heartbeat_task = None

    async def _heartbeat(self):
        """Grava sinal de vida; se o event loop travar, o arquivo congela
        e o watchdog externo reinicia o processo."""
        path = os.getenv("HEARTBEAT_PATH", "")
        if not path:
            return
        while True:
            try:
                with open(path, "w") as fh:
                    fh.write(f"{time.time():.0f} ready={self.is_ready()} latency={self.latency:.3f}\n")
            except OSError:
                logger.warning("Não foi possível gravar o heartbeat")
            await asyncio.sleep(20)

    async def _on_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError
    ):
        # Erros de dentro do comando chegam embrulhados.
        original = getattr(error, "original", error)

        command_name = (
            interaction.command.qualified_name
            if interaction.command else "?"
        )
        context = (
            f"comando=/{command_name} "
            f"usuario={interaction.user.id} "
            f"guilda={interaction.guild_id} "
            f"canal={interaction.channel_id}"
        )

        if isinstance(error, app_commands.MissingPermissions):
            message = (
                "Você não tem permissão para usar este comando. "
                "Ele exige a permissão de gerenciar o servidor."
            )
            logger.warning("Permissão negada: %s", context)
        elif isinstance(error, app_commands.BotMissingPermissions):
            message = (
                "Eu não tenho as permissões necessárias para "
                "executar este comando neste servidor."
            )
            logger.warning("Bot sem permissão: %s", context)
        elif isinstance(error, app_commands.NoPrivateMessage):
            message = "Este comando só funciona dentro de um servidor."
            logger.warning("Comando de servidor usado em DM: %s", context)
        elif isinstance(error, app_commands.CommandOnCooldown):
            message = (
                f"Calma aí: tente de novo em "
                f"{error.retry_after:.0f} segundos."
            )
            logger.warning("Cooldown: %s", context)
        elif isinstance(error, app_commands.CheckFailure):
            message = "Você não pode usar este comando aqui."
            logger.warning("Check falhou: %s", context)
        else:
            message = (
                "Algo deu errado ao executar o comando. "
                "O erro foi registrado; tente de novo em instantes."
            )
            logger.error(
                "Erro em comando slash: %s",
                context,
                exc_info=original
            )

        try:
            if interaction.response.is_done():
                await interaction.followup.send(
                    message, ephemeral=True
                )
            else:
                await interaction.response.send_message(
                    message, ephemeral=True
                )
        except discord.HTTPException:
            # Interação expirada ou já respondida: nada a fazer
            # pelo usuário, o log acima já registrou o contexto.
            logger.warning(
                "Não foi possível responder o erro ao usuário: %s",
                context
            )

    async def setup_hook(self):
        self._heartbeat_task = asyncio.create_task(self._heartbeat())

        # Inicializa o banco de dados.
        await self.db.initialize()

        # Módulos do LOKI.
        extensions = (
            "cogs.general",
            "cogs.live_manager",
            "cogs.music_player",
            "cogs.gaming_manager",
            "cogs.community_manager",
            "cogs.temporary_rooms",
            "cogs.welcome_manager",
            "cogs.quest_manager",
            "cogs.rpg_manager",
            # "cogs.gartic_manager",  # desativado a pedido de Yuri (2026-12-17): Gartic externo voltou a funcionar; arquivo mantido
        )

        for extension in extensions:

            try:
                await self.load_extension(extension)

                logger.info(
                    "Módulo carregado: %s",
                    extension
                )

            except Exception:
                logger.exception(
                    "Falha ao carregar módulo: %s",
                    extension
                )

                raise

        # Sincronização dos comandos só quando solicitado
        # (SYNC_COMMANDS=1 no .env), para não gastar cota da API
        # do Discord a cada inicialização. Use a flag sempre que
        # criar, remover ou renomear comandos.
        if os.getenv("SYNC_COMMANDS", "").strip().lower() not in {"1", "true", "sim"}:
            logger.info(
                "Sincronização de comandos pulada (defina SYNC_COMMANDS=1 para sincronizar)."
            )
            return

        if settings.test_guild_id:

            guild = discord.Object(
                id=settings.test_guild_id
            )

            self.tree.copy_global_to(
                guild=guild
            )

            synced = await self.tree.sync(
                guild=guild
            )

            logger.info(
                "%s comandos sincronizados no servidor de teste.",
                len(synced)
            )

        else:

            synced = await self.tree.sync()

            logger.info(
                "%s comandos globais sincronizados.",
                len(synced)
            )

    async def on_ready(self):

        logger.info(
            "Conectado como %s (ID: %s)",
            self.user,
            self.user.id if self.user else "?"
        )

        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="a comunidade | /ajuda"
            )
        )

    async def close(self):

        await self.db.close()

        await super().close()
