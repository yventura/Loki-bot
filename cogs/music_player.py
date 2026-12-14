
import asyncio
import logging
import os
from typing import Optional

import discord
import wavelink
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)

MAX_QUEUE_SIZE = 100


class MusicPlayer(commands.Cog):
    """Player de música usando Lavalink, Wavelink e LavaSrc."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.node: Optional[wavelink.Node] = None
        self._stopping: set[int] = set()
        self._advance_locks: dict[int, asyncio.Lock] = {}

    async def cog_load(self) -> None:
        uri = os.getenv(
            "LAVALINK_URI",
            "http://127.0.0.1:2333"
        ).strip()

        password = os.getenv(
            "LAVALINK_PASSWORD",
            "youshallnotpass"
        ).strip()

        self.node = wavelink.Node(
            identifier="ventura-local",
            uri=uri,
            password=password,
            client=self.bot,
            retries=5,
        )

        try:
            await wavelink.Pool.connect(
                nodes=[self.node],
                client=self.bot
            )

            logger.info("Conexão com Lavalink iniciada: %s", uri)

        except Exception:
            logger.exception(
                "Não foi possível conectar ao Lavalink. "
                "Confirme se o servidor está iniciado."
            )
            raise

    async def cog_unload(self) -> None:
        try:
            await wavelink.Pool.close()
        except Exception:
            logger.exception("Erro ao encerrar Lavalink.")

    def _get_lock(self, guild_id: int) -> asyncio.Lock:
        if guild_id not in self._advance_locks:
            self._advance_locks[guild_id] = asyncio.Lock()

        return self._advance_locks[guild_id]

    def _prepare_search(self, pesquisa: str) -> str:
        """
        Mantém links originais e prepara pesquisas de texto
        sem adicionar prefixos duplicados.
        """
        pesquisa = pesquisa.strip()

        if pesquisa.lower().startswith(
            ("https://", "http://", "spotify:")
        ):
            return pesquisa

        return pesquisa

    async def _search_tracks(self, pesquisa: str):
        """
        Pesquisa por texto usando explicitamente YouTube Search.
        Links são enviados diretamente ao Lavalink/LavaSrc.
        """
        if pesquisa.lower().startswith(
            ("https://", "http://", "spotify:")
        ):
            return await wavelink.Playable.search(pesquisa)

        return await wavelink.Playable.search(
            pesquisa,
            source=wavelink.TrackSource.YouTube
        )

    async def _get_player(
        self,
        interaction: discord.Interaction,
        *,
        connect: bool,
    ) -> Optional[wavelink.Player]:

        if interaction.guild is None:
            await interaction.followup.send(
                "Este comando só pode ser usado dentro de um servidor.",
                ephemeral=True
            )
            return None

        member = interaction.user

        if not isinstance(member, discord.Member) or member.voice is None:
            await interaction.followup.send(
                "Entre em um canal de voz primeiro.",
                ephemeral=True
            )
            return None

        voice_channel = member.voice.channel
        voice_client = interaction.guild.voice_client

        if (
            voice_client is not None
            and not isinstance(voice_client, wavelink.Player)
        ):
            await interaction.followup.send(
                "Já existe outra conexão de voz ativa neste servidor.",
                ephemeral=True
            )
            return None

        player: Optional[wavelink.Player] = voice_client

        if player is None:
            if not connect:
                await interaction.followup.send(
                    "Não estou conectado a um canal de voz.",
                    ephemeral=True
                )
                return None

            try:
                player = await voice_channel.connect(
                    cls=wavelink.Player,
                    self_deaf=True,
                )

            except Exception:
                logger.exception("Falha ao conectar ao canal de voz.")

                await interaction.followup.send(
                    "Não consegui entrar no canal de voz. "
                    "Verifique minhas permissões.",
                    ephemeral=True
                )
                return None

        elif player.channel != voice_channel:
            if not connect:
                await interaction.followup.send(
                    "Você precisa estar no mesmo canal de voz que eu.",
                    ephemeral=True
                )
                return None

            try:
                await player.move_to(voice_channel)

            except Exception:
                logger.exception("Falha ao mudar de canal.")

                await interaction.followup.send(
                    "Não consegui mudar de canal de voz.",
                    ephemeral=True
                )
                return None

        return player

    @app_commands.command(
        name="play",
        description="Pesquisa uma música ou reproduz um link do YouTube ou Spotify."
    )
    @app_commands.describe(
        pesquisa="Nome da música ou link do YouTube/Spotify"
    )
    async def play(
        self,
        interaction: discord.Interaction,
        pesquisa: str
    ) -> None:

        await interaction.response.defer(thinking=True)

        consulta = self._prepare_search(pesquisa)

        try:
            node = wavelink.Pool.get_node()

            if node.status != wavelink.NodeStatus.CONNECTED:
                await interaction.followup.send(
                    "O servidor de áudio ainda não está conectado.",
                    ephemeral=True
                )
                return

            logger.info("Pesquisa musical recebida: %s", consulta)

            result = await self._search_tracks(consulta)

        except wavelink.LavalinkLoadException:
            logger.warning(
                "Lavalink não encontrou resultados para: %s",
                consulta
            )

            await interaction.followup.send(
                "Não consegui localizar essa música ou playlist. "
                "Confira o link ou tente outra pesquisa."
            )
            return

        except Exception:
            logger.exception("Erro ao pesquisar música: %s", consulta)

            await interaction.followup.send(
                "Ocorreu um erro na pesquisa. "
                "Verifique a conexão com o Lavalink."
            )
            return

        if not result:
            await interaction.followup.send(
                "Não encontrei nenhuma música com essa pesquisa."
            )
            return

        playlist_name = None

        if isinstance(result, wavelink.Playlist):
            playlist_name = result.name
            tracks = list(result.tracks)
        else:
            tracks = list(result)

        if not tracks:
            await interaction.followup.send(
                "Encontrei a playlist, mas ela não contém faixas reproduzíveis."
            )
            return

        player = await self._get_player(
            interaction,
            connect=True
        )

        if player is None:
            return

        guild_id = interaction.guild_id

        if guild_id is None:
            return

        async with self._get_lock(guild_id):

            available_slots = MAX_QUEUE_SIZE - len(player.queue)

            if available_slots <= 0:
                await interaction.followup.send(
                    f"A fila já atingiu o limite de {MAX_QUEUE_SIZE} músicas."
                )
                return

            accepted_tracks = tracks[:available_slots]

            player.queue.put(accepted_tracks)

            started_now = False

            if player.current is None and not player.queue.is_empty:
                next_track = player.queue.get()

                try:
                    await player.play(next_track)
                    started_now = True

                except Exception:
                    logger.exception(
                        "Falha ao iniciar a primeira faixa: %s",
                        next_track.title
                    )

                    await interaction.followup.send(
                        "Encontrei a música, mas o servidor de áudio "
                        "não conseguiu iniciar a reprodução."
                    )
                    return

        if playlist_name:
            message = (
                f"Playlist **{discord.utils.escape_markdown(playlist_name)}** "
                f"adicionada. {len(accepted_tracks)} faixa(s) incluída(s) na fila."
            )

        else:
            first_track = tracks[0]
            title = discord.utils.escape_markdown(first_track.title)

            message = f"Música **{title}** adicionada à fila."

            if started_now:
                message = f"Tocando agora: **{title}**."

        if len(accepted_tracks) < len(tracks):
            message += (
                f"\nA fila atingiu o limite. "
                f"{len(tracks) - len(accepted_tracks)} faixa(s) ficaram de fora."
            )

        await interaction.followup.send(message)

    @app_commands.command(
        name="skip",
        description="Pula a música que está tocando."
    )
    async def skip(
        self,
        interaction: discord.Interaction
    ) -> None:

        await interaction.response.defer(thinking=True)

        player = await self._get_player(
            interaction,
            connect=False
        )

        if player is None:
            return

        if player.current is None:
            await interaction.followup.send(
                "Não há nenhuma música tocando."
            )
            return

        skipped = player.current

        await player.skip()

        title = discord.utils.escape_markdown(skipped.title)

        await interaction.followup.send(
            f"Música pulada: **{title}**."
        )

    @app_commands.command(
        name="pause",
        description="Pausa a música atual ou retoma a reprodução."
    )
    async def pause(
        self,
        interaction: discord.Interaction
    ) -> None:

        await interaction.response.defer(thinking=True)

        player = await self._get_player(
            interaction,
            connect=False
        )

        if player is None:
            return

        if player.current is None:
            await interaction.followup.send(
                "Não há nenhuma música para pausar ou retomar."
            )
            return

        should_pause = not player.paused

        await player.pause(should_pause)

        if should_pause:
            await interaction.followup.send(
                "Reprodução pausada."
            )
        else:
            await interaction.followup.send(
                "Reprodução retomada."
            )

    @app_commands.command(
        name="stop",
        description="Encerra a reprodução, limpa a fila e desconecta o bot."
    )
    async def stop(
        self,
        interaction: discord.Interaction
    ) -> None:

        await interaction.response.defer(thinking=True)

        player = await self._get_player(
            interaction,
            connect=False
        )

        if player is None:
            return

        guild_id = interaction.guild_id

        if guild_id is None:
            return

        self._stopping.add(guild_id)

        try:
            player.queue.clear()
            await player.disconnect()

        finally:
            self._stopping.discard(guild_id)

        await interaction.followup.send(
            "Reprodução encerrada, fila limpa e bot desconectado."
        )

    @commands.Cog.listener()
    async def on_wavelink_node_ready(
        self,
        payload: wavelink.NodeReadyEventPayload
    ) -> None:

        logger.info(
            "Lavalink conectado e pronto: %s",
            payload.node.identifier
        )

    @commands.Cog.listener()
    async def on_wavelink_node_disconnected(
        self,
        payload: wavelink.NodeDisconnectedEventPayload
    ) -> None:

        logger.warning(
            "Lavalink desconectado: %s",
            payload.node.identifier
        )

    @commands.Cog.listener()
    async def on_wavelink_track_end(
        self,
        payload: wavelink.TrackEndEventPayload
    ) -> None:

        player = payload.player

        if player is None or player.guild is None:
            return

        guild_id = player.guild.id

        if guild_id in self._stopping:
            return

        if payload.reason not in {"finished", "stopped"}:
            return

        async with self._get_lock(guild_id):

            if guild_id in self._stopping or not player.connected:
                return

            while not player.queue.is_empty:

                next_track = player.queue.get()

                try:
                    await player.play(next_track)
                    return

                except Exception:
                    logger.exception(
                        "Falha ao iniciar a próxima faixa: %s",
                        next_track.title
                    )

            logger.info(
                "Fila finalizada no servidor %s.",
                guild_id
            )

    @commands.Cog.listener()
    async def on_wavelink_track_exception(
        self,
        payload: wavelink.TrackExceptionEventPayload
    ) -> None:

        logger.error(
            "Erro ao reproduzir faixa %s: %s",
            payload.track.title,
            payload.exception
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MusicPlayer(bot))
