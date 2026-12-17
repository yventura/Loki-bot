"""Testes da Fase 0 (segurança e não derrubar o bot).

Cobre: permissões do /live (0.1), handler global de erros (0.2),
template de boas-vindas seguro (0.3) e Lavalink degradando sem
derrubar a subida (0.4). Nada aqui toca rede nem banco real.
"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord import app_commands

import tests.support as _support  # sys.path do projeto

_PROJECT_ROOT = _support.PROJECT_ROOT
from cogs.live_manager import LiveManager
from cogs.music_player import MusicPlayer
from cogs.welcome_manager import (
    DEFAULT_WELCOME_MESSAGE,
    WelcomeManager,
    validate_template,
)


def fake_interaction(*, manage_guild=False, guild=True):
    return SimpleNamespace(
        guild=SimpleNamespace(id=111) if guild else None,
        guild_id=111 if guild else None,
        channel_id=333,
        user=SimpleNamespace(id=222),
        permissions=discord.Permissions(manage_guild=manage_guild),
        command=SimpleNamespace(qualified_name="live adicionar"),
        response=SimpleNamespace(
            is_done=lambda: False,
            send_message=AsyncMock(),
        ),
        followup=SimpleNamespace(send=AsyncMock()),
    )


class LivePermissionsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = LiveManager(SimpleNamespace(db=None))

    async def run_checks(self, name, interaction):
        command = self.cog.live.get_command(name)
        for check in command.checks:
            result = check(interaction)
            if result is not None and hasattr(result, "__await__"):
                await result

    async def test_membro_comum_barrado_nos_comandos_admin(self):
        for name in ("adicionar", "remover", "configurar", "testar"):
            with self.assertRaises(app_commands.MissingPermissions):
                await self.run_checks(name, fake_interaction())

    async def test_manage_guild_passa(self):
        for name in ("adicionar", "remover", "configurar", "testar"):
            await self.run_checks(
                name, fake_interaction(manage_guild=True)
            )

    async def test_listar_e_status_livres_no_servidor(self):
        for name in ("listar", "status"):
            await self.run_checks(name, fake_interaction())

    async def test_comandos_de_servidor_marcados_guild_only(self):
        # guild_only não é check em runtime: é a marcação que faz
        # o Discord nem oferecer o comando em DM.
        for name in (
            "adicionar", "remover", "configurar",
            "testar", "listar", "status",
        ):
            command = self.cog.live.get_command(name)
            self.assertTrue(command.guild_only, name)

    async def test_verificar_continua_liberado(self):
        command = self.cog.live.get_command("verificar")
        self.assertEqual(command.checks, [])
        self.assertFalse(command.guild_only)


class WelcomeTemplateTest(unittest.TestCase):
    def test_template_valido(self):
        self.assertIsNone(
            validate_template("Oi {membro}, bem-vindo ao {servidor}!")
        )
        self.assertIsNone(validate_template("Sem placeholder."))
        self.assertIsNone(validate_template("Chaves literais: {{oi}}"))

    def test_placeholder_desconhecido_rejeitado(self):
        self.assertIsNotNone(validate_template("Oi {usuario}!"))

    def test_posicional_e_atributo_rejeitados(self):
        self.assertIsNotNone(validate_template("Oi {}!"))
        self.assertIsNotNone(validate_template("Oi {0}!"))
        self.assertIsNotNone(validate_template("Oi {membro.nome}!"))

    def test_chaves_malformadas_rejeitadas(self):
        self.assertIsNotNone(validate_template("Oi {membro!"))

    def test_fallback_no_envio_com_template_invalido(self):
        cog = WelcomeManager(SimpleNamespace(db=None))
        member = SimpleNamespace(
            mention="<@222>",
            display_name="Yuri",
            id=222,
            guild=SimpleNamespace(id=111, name="Caos", member_count=10),
        )
        result = cog.format_message_safe(
            "Oi {usuario}!", member, DEFAULT_WELCOME_MESSAGE
        )
        self.assertIn("<@222>", result)
        self.assertNotIn("{usuario}", result)


class MusicDegradeTest(unittest.IsolatedAsyncioTestCase):
    async def test_sem_senha_sobe_sem_musica(self):
        cog = MusicPlayer(SimpleNamespace())
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LAVALINK_PASSWORD", None)
            await cog.cog_load()  # não pode levantar
        self.assertFalse(cog.available)

    async def test_no_fora_do_ar_nao_derruba(self):
        cog = MusicPlayer(SimpleNamespace())
        with patch.dict(
            os.environ,
            {
                "LAVALINK_URI": "http://127.0.0.1:9",
                "LAVALINK_PASSWORD": "teste",
            },
        ), patch(
            "cogs.music_player.wavelink.Node", MagicMock()
        ), patch(
            "cogs.music_player.wavelink.Pool.connect",
            AsyncMock(side_effect=RuntimeError("nó fora do ar")),
        ):
            await cog.cog_load()  # não pode levantar
        self.assertFalse(cog.available)


class GlobalErrorHandlerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        os.environ.setdefault(
            "DATABASE_PATH", "/tmp/loki-fase0-test.sqlite3"
        )
        from bot import LokiBot

        self.bot = LokiBot()

    async def test_permissao_negada_responde_efemero(self):
        interaction = fake_interaction()
        await self.bot._on_app_command_error(
            interaction,
            app_commands.MissingPermissions(["manage_guild"]),
        )
        interaction.response.send_message.assert_awaited_once()
        _, kwargs = interaction.response.send_message.call_args
        self.assertTrue(kwargs["ephemeral"])

    async def test_erro_interno_responde_amigavel(self):
        interaction = fake_interaction()
        await self.bot._on_app_command_error(
            interaction,
            app_commands.AppCommandError("boom"),
        )
        interaction.response.send_message.assert_awaited_once()
        args, kwargs = interaction.response.send_message.call_args
        self.assertIn("Algo deu errado", args[0])
        self.assertTrue(kwargs["ephemeral"])


if __name__ == "__main__":
    unittest.main()
