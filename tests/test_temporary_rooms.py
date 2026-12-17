"""Testes das salas temporárias (cogs/temporary_rooms.py).

Cobre o ciclo de vida da sala: configuração/cache do canal-gatilho,
criação ao entrar no gatilho, exclusão ao esvaziar, limpeza de
registros órfãos e as proteções que impedem apagar canal que não é
sala temporária (ou que ainda tem gente). Discord é todo mockado;
o banco é o SQLite temporário do BotTestCase.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

import tests.support as _support  # sys.path do projeto
from tests.support import BotTestCase

from cogs.temporary_rooms import TemporaryRooms

TRIGGER_ID = 444_000_444
ROOM_ID = 555_000_555


def voice_channel(channel_id, *, guild=None, members=(), name="Sala"):
    """VoiceChannel falso que passa no isinstance do cog."""
    channel = MagicMock(spec=discord.VoiceChannel)
    channel.id = channel_id
    channel.name = name
    channel.members = list(members)
    channel.guild = guild
    channel.category = SimpleNamespace(id=999)
    channel.mention = f"<#{channel_id}>"
    channel.delete = AsyncMock()
    return channel


def http_error(cls, status):
    response = MagicMock()
    response.status = status
    response.reason = "erro de teste"
    return cls(response, "erro de teste")


class TemporaryRoomsTest(BotTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.guild = SimpleNamespace(
            id=self.guild_id, name="Servidor de teste",
            create_voice_channel=AsyncMock(),
            get_channel=lambda channel_id: None,
        )
        self.bot.get_guild = lambda guild_id: self.guild
        self.cog = TemporaryRooms(self.bot)
        await self.cog.cog_load()
        self.trigger = voice_channel(
            TRIGGER_ID, guild=self.guild, name="➕ Criar sala"
        )

    async def configure_trigger(self):
        await self.db.execute(
            "INSERT INTO temp_voice_settings VALUES (?, ?, 'agora')",
            (self.guild_id, TRIGGER_ID),
        )
        self.cog._trigger_channels.clear()

    def make_member(self, *, in_channel=None, bot=False):
        return SimpleNamespace(
            id=self.user_id, bot=bot, guild=self.guild,
            display_name="Yuri",
            voice=SimpleNamespace(channel=in_channel)
            if in_channel is not None else None,
            move_to=AsyncMock(),
        )

    async def room_rows(self):
        return await self.db.fetch_all(
            "SELECT channel_id, guild_id, owner_id FROM temp_voice_channels"
        )

    # -- configuração e cache -------------------------------------------

    async def test_trigger_cache_e_configurar_atualiza_cache(self):
        self.assertIsNone(
            await self.cog.get_trigger_channel_id(self.guild_id)
        )
        # Mudança direta no banco não fura o cache já populado...
        await self.configure_trigger()
        self.cog._trigger_channels[self.guild_id] = None
        self.assertIsNone(
            await self.cog.get_trigger_channel_id(self.guild_id)
        )
        # ...mas o /sala configurar grava no banco E no cache.
        interaction = SimpleNamespace(
            guild_id=self.guild_id,
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        command = self.cog.sala.get_command("configurar")
        await command.callback(self.cog, interaction, self.trigger)
        self.assertEqual(
            await self.cog.get_trigger_channel_id(self.guild_id),
            TRIGGER_ID,
        )
        interaction.response.send_message.assert_awaited_once()

    async def test_cleanup_remove_orfa_e_mantem_valida_e_sem_guild(self):
        existing = voice_channel(ROOM_ID, guild=self.guild)
        self.guild.get_channel = (
            lambda channel_id: existing if channel_id == ROOM_ID else None
        )
        for channel_id, guild_id in (
            (ROOM_ID, self.guild_id),          # existe: mantém
            (ROOM_ID + 1, self.guild_id),      # sumiu: apaga registro
            (ROOM_ID + 2, self.guild_id + 1),  # guild fora do cache: mantém
        ):
            await self.db.execute(
                "INSERT INTO temp_voice_channels VALUES (?, ?, ?)",
                (channel_id, guild_id, self.user_id),
            )
        self.bot.get_guild = (
            lambda guild_id: self.guild if guild_id == self.guild_id else None
        )

        await self.cog.cleanup_invalid_rooms()

        remaining = {row["channel_id"] for row in await self.room_rows()}
        self.assertEqual(remaining, {ROOM_ID, ROOM_ID + 2})
        self.assertIn(ROOM_ID, self.cog._temp_room_ids)
        self.assertNotIn(ROOM_ID + 1, self.cog._temp_room_ids)

    # -- criação ---------------------------------------------------------

    async def test_cria_sala_registra_e_move_membro(self):
        await self.configure_trigger()
        room = voice_channel(ROOM_ID, guild=self.guild, name="Sala de Yuri")
        self.guild.create_voice_channel = AsyncMock(return_value=room)
        member = self.make_member(in_channel=self.trigger)

        await self.cog.create_temporary_room(member, self.trigger)

        self.guild.create_voice_channel.assert_awaited_once()
        kwargs = self.guild.create_voice_channel.await_args.kwargs
        self.assertEqual(kwargs["name"], "Sala de Yuri")
        self.assertIs(kwargs["category"], self.trigger.category)
        rows = await self.room_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["channel_id"], ROOM_ID)
        self.assertEqual(rows[0]["owner_id"], self.user_id)
        self.assertIn(ROOM_ID, self.cog._temp_room_ids)
        member.move_to.assert_awaited_once_with(
            room, reason="Entrada em sala temporária"
        )

    async def test_nao_cria_se_membro_ja_saiu_do_gatilho(self):
        await self.configure_trigger()
        other = voice_channel(ROOM_ID + 9, guild=self.guild)
        for member in (
            self.make_member(in_channel=None),        # desconectou
            self.make_member(in_channel=other),       # foi pra outro canal
        ):
            await self.cog.create_temporary_room(member, self.trigger)
        self.guild.create_voice_channel.assert_not_awaited()
        self.assertEqual(await self.room_rows(), [])

    async def test_nao_cria_se_gatilho_mudou(self):
        # Configuração trocou entre o evento e a criação: não cria.
        await self.configure_trigger()
        stale_trigger = voice_channel(TRIGGER_ID + 1, guild=self.guild)
        member = self.make_member(in_channel=stale_trigger)
        await self.cog.create_temporary_room(member, stale_trigger)
        self.guild.create_voice_channel.assert_not_awaited()

    async def test_falha_ao_mover_apaga_sala_e_registro(self):
        await self.configure_trigger()
        room = voice_channel(ROOM_ID, guild=self.guild, name="Sala de Yuri")
        self.guild.create_voice_channel = AsyncMock(return_value=room)
        member = self.make_member(in_channel=self.trigger)
        member.move_to = AsyncMock(
            side_effect=http_error(discord.Forbidden, 403)
        )

        await self.cog.create_temporary_room(member, self.trigger)

        room.delete.assert_awaited_once()
        self.assertEqual(await self.room_rows(), [])
        self.assertNotIn(ROOM_ID, self.cog._temp_room_ids)

    # -- exclusão --------------------------------------------------------

    async def seed_room(self, members=()):
        room = voice_channel(
            ROOM_ID, guild=self.guild, members=members, name="Sala de Yuri"
        )
        await self.db.execute(
            "INSERT INTO temp_voice_channels VALUES (?, ?, ?)",
            (ROOM_ID, self.guild_id, self.user_id),
        )
        self.cog._temp_room_ids.add(ROOM_ID)
        return room

    async def test_apaga_sala_temporaria_vazia(self):
        room = await self.seed_room()
        await self.cog.delete_empty_room(room)
        room.delete.assert_awaited_once()
        self.assertEqual(await self.room_rows(), [])
        self.assertNotIn(ROOM_ID, self.cog._temp_room_ids)

    async def test_nao_apaga_sala_com_gente_nem_canal_comum(self):
        member = self.make_member()
        room = await self.seed_room(members=[member])
        await self.cog.delete_empty_room(room)
        room.delete.assert_not_awaited()
        self.assertEqual(len(await self.room_rows()), 1)

        # Canal de voz comum (não é sala temporária) vazio: intocado.
        common = voice_channel(TRIGGER_ID, guild=self.guild)
        await self.cog.delete_empty_room(common)
        common.delete.assert_not_awaited()

        # Canal de texto nem entra na regra.
        text = MagicMock(spec=discord.TextChannel)
        text.id = ROOM_ID
        text.members = []
        await self.cog.delete_empty_room(text)

    async def test_sala_ja_apagada_no_discord_limpa_registro(self):
        room = await self.seed_room()
        room.delete = AsyncMock(
            side_effect=http_error(discord.NotFound, 404)
        )
        await self.cog.delete_empty_room(room)
        self.assertEqual(await self.room_rows(), [])
        self.assertNotIn(ROOM_ID, self.cog._temp_room_ids)

    async def test_sem_permissao_para_apagar_mantem_registro(self):
        room = await self.seed_room()
        room.delete = AsyncMock(
            side_effect=http_error(discord.Forbidden, 403)
        )
        await self.cog.delete_empty_room(room)
        # Registro fica: a sala continua existindo e pode ser
        # limpa depois (ex.: quando a permissão voltar).
        self.assertEqual(len(await self.room_rows()), 1)
        self.assertIn(ROOM_ID, self.cog._temp_room_ids)

    # -- evento de voz ----------------------------------------------------

    async def test_evento_ignora_bot_e_mute_sem_troca_de_canal(self):
        self.cog.create_temporary_room = AsyncMock()
        self.cog.delete_empty_room = AsyncMock()
        state = SimpleNamespace(channel=self.trigger)

        await self.cog.on_voice_state_update(
            self.make_member(bot=True), SimpleNamespace(channel=None), state
        )
        await self.cog.on_voice_state_update(
            self.make_member(), state, state  # mute/deafen
        )
        self.cog.create_temporary_room.assert_not_awaited()
        self.cog.delete_empty_room.assert_not_awaited()

    async def test_evento_entrar_no_gatilho_cria_e_sair_apaga(self):
        await self.configure_trigger()
        self.cog.create_temporary_room = AsyncMock()
        self.cog.delete_empty_room = AsyncMock()
        member = self.make_member(in_channel=self.trigger)
        empty = SimpleNamespace(channel=None)

        await self.cog.on_voice_state_update(
            member, empty, SimpleNamespace(channel=self.trigger)
        )
        self.cog.create_temporary_room.assert_awaited_once_with(
            member, self.trigger
        )

        room = voice_channel(ROOM_ID, guild=self.guild)
        await self.cog.on_voice_state_update(
            member, SimpleNamespace(channel=room), empty
        )
        self.cog.delete_empty_room.assert_awaited_once_with(room)

    async def test_status_sem_configuracao_avisa(self):
        interaction = SimpleNamespace(
            guild_id=self.guild_id, guild=self.guild,
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        command = self.cog.sala.get_command("status")
        await command.callback(self.cog, interaction)
        args, kwargs = interaction.response.send_message.await_args
        self.assertIn("ainda não foi configurado", args[0])
        self.assertTrue(kwargs["ephemeral"])
