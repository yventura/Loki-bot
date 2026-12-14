
import logging

import discord
from discord.ext import commands

from config import settings
from database import Database


logger = logging.getLogger(__name__)


class VenturaBot(commands.Bot):

    def __init__(self):

        intents = discord.Intents.default()

        intents.guilds = True
        intents.members = True
        intents.voice_states = True

        # Necessário para o sistema de XP e proteção contra flood.
        intents.message_content = True

        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None
        )

        self.db = Database(settings.database_path)

    async def setup_hook(self):

        # Inicializa o banco de dados.
        await self.db.initialize()

        # Módulos do LOKI.
        extensions = (
            "cogs.general",
            "cogs.live_manager",
            "cogs.music_player",
            "cogs.gaming_manager",
            "cogs.community_manager",
            "cogs.quiz",
            "cogs.moderation",
            "cogs.informacao",
            "cogs.temporary_rooms",
            "cogs.welcome_manager",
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

        # Sincronização dos comandos.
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
