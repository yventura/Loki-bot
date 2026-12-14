
import asyncio
import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands


class TemporaryRooms(commands.Cog):
    """Criação e gerenciamento automático de salas temporárias."""

    sala = app_commands.Group(
        name="sala",
        description="Configura o sistema de salas temporárias."
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.guild_locks: dict[int, asyncio.Lock] = {}

    def get_guild_lock(self, guild_id: int) -> asyncio.Lock:
        if guild_id not in self.guild_locks:
            self.guild_locks[guild_id] = asyncio.Lock()

        return self.guild_locks[guild_id]

    async def cog_load(self):
        await self.bot.db.execute("""
            CREATE TABLE IF NOT EXISTS temp_voice_settings (
                guild_id INTEGER PRIMARY KEY,
                trigger_channel_id INTEGER NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        await self.bot.db.execute("""
            CREATE TABLE IF NOT EXISTS temp_voice_channels (
                channel_id INTEGER PRIMARY KEY,
                guild_id INTEGER NOT NULL,
                owner_id INTEGER NOT NULL
            )
        """)

        await self.cleanup_invalid_rooms()

    async def cleanup_invalid_rooms(self):
        records = await self.bot.db.fetch_all("""
            SELECT channel_id, guild_id
            FROM temp_voice_channels
        """)

        for record in records:
            guild = self.bot.get_guild(record["guild_id"])

            if guild is None:
                continue

            channel = guild.get_channel(record["channel_id"])

            if channel is None:
                await self.bot.db.execute("""
                    DELETE FROM temp_voice_channels
                    WHERE channel_id = ?
                """, (record["channel_id"],))

    @sala.command(
        name="configurar",
        description="Define o canal que cria salas temporárias."
    )
    @app_commands.describe(
        canal="Canal de voz utilizado para criar novas salas."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def configurar(
        self,
        interaction: discord.Interaction,
        canal: discord.VoiceChannel
    ):
        await self.bot.db.execute("""
            INSERT INTO temp_voice_settings (
                guild_id,
                trigger_channel_id,
                updated_at
            )
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id)
            DO UPDATE SET
                trigger_channel_id = excluded.trigger_channel_id,
                updated_at = excluded.updated_at
        """, (
            interaction.guild_id,
            canal.id,
            datetime.now(timezone.utc).isoformat()
        ))

        embed = discord.Embed(
            title="🔊 Sistema de Salas Configurado",
            description=(
                f"O canal {canal.mention} agora cria salas temporárias.\n\n"
                "**Funcionamento:**\n"
                "• Entre no canal para criar sua sala.\n"
                "• O LOKI criará uma sala com seu nome.\n"
                "• Você será movido automaticamente.\n"
                "• A sala será excluída quando ficar vazia."
            ),
            color=discord.Color.green()
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    @sala.command(
        name="status",
        description="Consulta a configuração das salas temporárias."
    )
    async def status(self, interaction: discord.Interaction):
        settings = await self.bot.db.fetch_one("""
            SELECT trigger_channel_id
            FROM temp_voice_settings
            WHERE guild_id = ?
        """, (interaction.guild_id,))

        if not settings:
            await interaction.response.send_message(
                "⚠️ O sistema de salas temporárias ainda não foi configurado.",
                ephemeral=True
            )
            return

        channel = interaction.guild.get_channel(
            settings["trigger_channel_id"]
        )

        if channel is None:
            description = (
                "⚠️ O canal configurado não existe mais. "
                "Configure outro canal usando `/sala configurar`."
            )
        else:
            description = (
                f"**Canal de criação:** {channel.mention}\n\n"
                "O sistema está configurado e pronto para funcionar."
            )

        embed = discord.Embed(
            title="🔊 Status das Salas Temporárias",
            description=description,
            color=discord.Color.blurple()
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState
    ):
        if member.bot:
            return

        guild = member.guild

        if after.channel is not None:
            settings = await self.bot.db.fetch_one("""
                SELECT trigger_channel_id
                FROM temp_voice_settings
                WHERE guild_id = ?
            """, (guild.id,))

            if (
                settings
                and after.channel.id == settings["trigger_channel_id"]
                and (
                    before.channel is None
                    or before.channel.id != after.channel.id
                )
            ):
                await self.create_temporary_room(member, after.channel)

        if before.channel is not None:
            await self.delete_empty_room(before.channel)

    async def create_temporary_room(
        self,
        member: discord.Member,
        trigger_channel: discord.VoiceChannel
    ):
        guild = member.guild

        async with self.get_guild_lock(guild.id):
            settings = await self.bot.db.fetch_one("""
                SELECT trigger_channel_id
                FROM temp_voice_settings
                WHERE guild_id = ?
            """, (guild.id,))

            if not settings:
                return

            if settings["trigger_channel_id"] != trigger_channel.id:
                return

            if member.voice is None:
                return

            if member.voice.channel is None:
                return

            if member.voice.channel.id != trigger_channel.id:
                return

            room_name = f"Sala de {member.display_name}"

            try:
                room = await guild.create_voice_channel(
                    name=room_name,
                    category=trigger_channel.category,
                    reason=f"Sala temporária criada para {member}"
                )

                await self.bot.db.execute("""
                    INSERT INTO temp_voice_channels (
                        channel_id,
                        guild_id,
                        owner_id
                    )
                    VALUES (?, ?, ?)
                """, (
                    room.id,
                    guild.id,
                    member.id
                ))

                await member.move_to(
                    room,
                    reason="Entrada em sala temporária"
                )

                logging.info(
                    "Sala temporária criada: %s (%s)",
                    room.name,
                    room.id
                )

            except discord.Forbidden:
                logging.warning(
                    "Permissão insuficiente para criar ou mover "
                    "membro para sala temporária em %s.",
                    guild.name
                )

                if "room" in locals():
                    await self.remove_room_record(room.id)
                    try:
                        await room.delete(
                            reason="Falha ao mover membro para a sala"
                        )
                    except discord.HTTPException:
                        pass

            except discord.HTTPException:
                logging.exception(
                    "Erro ao criar sala temporária para %s.",
                    member
                )

                if "room" in locals():
                    await self.remove_room_record(room.id)
                    try:
                        await room.delete(
                            reason="Erro durante a criação da sala"
                        )
                    except discord.HTTPException:
                        pass

    async def delete_empty_room(
        self,
        channel: discord.VoiceChannel
    ):
        if not isinstance(channel, discord.VoiceChannel):
            return

        if channel.members:
            return

        async with self.get_guild_lock(channel.guild.id):
            record = await self.bot.db.fetch_one("""
                SELECT channel_id
                FROM temp_voice_channels
                WHERE channel_id = ?
                AND guild_id = ?
            """, (
                channel.id,
                channel.guild.id
            ))

            if not record:
                return

            if channel.members:
                return

            try:
                await channel.delete(
                    reason="Sala temporária ficou vazia"
                )

                await self.remove_room_record(channel.id)

                logging.info(
                    "Sala temporária excluída: %s (%s)",
                    channel.name,
                    channel.id
                )

            except discord.NotFound:
                await self.remove_room_record(channel.id)

            except discord.Forbidden:
                logging.warning(
                    "Sem permissão para excluir a sala %s.",
                    channel.id
                )

            except discord.HTTPException:
                logging.exception(
                    "Erro ao excluir sala temporária %s.",
                    channel.id
                )

    async def remove_room_record(self, channel_id: int):
        await self.bot.db.execute("""
            DELETE FROM temp_voice_channels
            WHERE channel_id = ?
        """, (channel_id,))

    @configurar.error
    async def configurar_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError
    ):
        if isinstance(error, app_commands.MissingPermissions):
            message = "Você precisa ser administrador para configurar o sistema."
        else:
            logging.exception(
                "Erro no comando /sala configurar:",
                exc_info=error
            )
            message = "Ocorreu um erro ao configurar o sistema."

        if interaction.response.is_done():
            await interaction.followup.send(
                message,
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                message,
                ephemeral=True
            )


async def setup(bot: commands.Bot):
    await bot.add_cog(TemporaryRooms(bot))
