"""Teste de fumaça do painel /ajuda (cogs/general.py).

O painel é uma lista escrita à mão, então ele descola da realidade
com facilidade (foi assim que o antigo /informacao sobreviveu no
texto depois de removido). Estes testes comparam a lista do painel
com os comandos que os cogs realmente registram.

Divergências conhecidas em 2026-12-17 (bugs para Yuri decidir,
documentados aqui para o teste avisar quando forem corrigidos):
- o painel lista 6 comandos /gartic, mas o cog está desativado
  em bot.py — são comandos fantasmas para o usuário;
- /volume, /grave e /som existem e não aparecem no painel.
"""

import importlib
import inspect
import re
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from discord import app_commands
from discord.ext import commands

import tests.support as _support  # noqa: F401  (sys.path do projeto)

from cogs.general import AjudaView, General

# Mesmos cogs que bot.py carrega (gartic desativado de propósito).
ENABLED_COGS = [
    "general", "live_manager", "music_player", "gaming_manager",
    "community_manager", "temporary_rooms", "welcome_manager",
    "quest_manager", "rpg_manager",
]

KNOWN_GHOSTS = {
    "gartic start", "gartic pause", "gartic skip",
    "gartic dica", "gartic imagem", "gartic encerrar",
}
KNOWN_MISSING = {"volume", "grave", "som"}


def real_command_names():
    """Comandos-folha registrados pelos cogs habilitados."""
    names = set()
    fake_bot = SimpleNamespace(db=None, latency=0)
    for module_name in ENABLED_COGS:
        module = importlib.import_module(f"cogs.{module_name}")
        for obj in vars(module).values():
            if (
                inspect.isclass(obj)
                and issubclass(obj, commands.Cog)
                and obj.__module__ == module.__name__
            ):
                for command in obj(fake_bot).get_app_commands():
                    if hasattr(command, "walk_commands"):
                        # Só folhas: grupo pai (ex.: "rpg ficha") não
                        # é comando executável.
                        names.update(
                            sub.qualified_name
                            for sub in command.walk_commands()
                            if not isinstance(sub, app_commands.Group)
                        )
                    else:
                        names.add(command.qualified_name)
    return names


def listed_command_names(view):
    names = set()
    for data in view.categories.values():
        for command, _description in data["commands"]:
            names.update(re.findall(r"`/([^`]+)`", command))
    return names


class AjudaPanelTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.author = SimpleNamespace(id=222)
        self.view = AjudaView(self.author)

    def test_painel_sem_comandos_fantasmas_alem_dos_conhecidos(self):
        listed = listed_command_names(self.view)
        self.assertNotIn("informacao", listed)
        ghosts = listed - real_command_names()
        self.assertEqual(
            ghosts, KNOWN_GHOSTS,
            "fantasmas novos no /ajuda (ou gartic voltou/corrigido: "
            "atualize KNOWN_GHOSTS)",
        )

    def test_todo_comando_real_aparece_no_painel(self):
        missing = real_command_names() - listed_command_names(self.view)
        self.assertEqual(
            missing, KNOWN_MISSING,
            "comando real fora do /ajuda (ou painel corrigido: "
            "atualize KNOWN_MISSING)",
        )

    def test_categorias_consistentes_e_embeds_montam(self):
        for category, data in self.view.categories.items():
            self.assertTrue(data["emoji"], category)
            self.assertTrue(data["description"], category)
            self.assertTrue(data["commands"], category)
            # Limite do Discord para descrição de opção do select.
            self.assertLessEqual(len(data["description"]), 100, category)
            embed = self.view.build_category_embed(category)
            self.assertIn(category, embed.title)
            for command, _ in data["commands"]:
                self.assertIn(command, embed.fields[0].value)

        home = self.view.build_home_embed()
        self.assertEqual(
            len(home.fields), len(self.view.categories)
        )
        # O select oferece todas as categorias menos a atual.
        select = self.view.children[0]
        self.assertEqual(
            len(select.options), len(self.view.categories)
        )

    async def test_painel_so_responde_ao_autor_e_ping(self):
        other = SimpleNamespace(
            user=SimpleNamespace(id=999),
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        self.assertFalse(await self.view.interaction_check(other))
        other.response.send_message.assert_awaited_once()

        own = SimpleNamespace(
            user=self.author,
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        self.assertTrue(await self.view.interaction_check(own))

        cog = General(SimpleNamespace(latency=0.042))
        interaction = SimpleNamespace(
            response=SimpleNamespace(send_message=AsyncMock())
        )
        await cog.ping.callback(cog, interaction)
        args, kwargs = interaction.response.send_message.await_args
        self.assertIn("42 ms", args[0])
        self.assertTrue(kwargs["ephemeral"])
