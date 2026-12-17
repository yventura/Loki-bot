"""Testes dos comandos de brincadeira (cogs/gaming_manager.py).

O módulo não guarda estado: o que importa validar é o sorteio só
pegar gente de verdade (nunca bot), a previsão ser estável no dia
(mesma pessoa, mesmo dia, mesma previsão) e os comandos recusarem
rodar em DM em vez de quebrar.
"""

import random
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import tests.support as _support  # noqa: F401  (sys.path do projeto)

from cogs.gaming_manager import (
    CULPADO_SITUACOES,
    JULGAMENTO_ACUSACOES,
    JULGAMENTO_SENTENCAS,
    PREVISOES,
    PROCURADO_CRIMES,
    GamingManager,
)


def fake_member(user_id, name="Yuri", *, bot=False):
    return SimpleNamespace(
        id=user_id, bot=bot, display_name=name,
        mention=f"<@{user_id}>",
        display_avatar=SimpleNamespace(url="https://example.invalid/a.png"),
    )


def fake_interaction(*, guild_members=None, user=None):
    guild = None
    if guild_members is not None:
        guild = SimpleNamespace(id=111, members=guild_members)
    return SimpleNamespace(
        guild=guild,
        user=user or fake_member(222),
        response=SimpleNamespace(send_message=AsyncMock()),
    )


class GamingManagerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = GamingManager(SimpleNamespace())

    def sent_embed(self, interaction):
        return interaction.response.send_message.await_args.kwargs["embed"]

    def test_sorteio_ignora_bots_e_sem_gente_retorna_none(self):
        guild = SimpleNamespace(members=[
            fake_member(1, bot=True), fake_member(2, bot=True),
        ])
        self.assertIsNone(GamingManager._get_random_member(guild))
        self.assertIsNone(
            GamingManager._get_random_member(SimpleNamespace(members=[]))
        )
        human = fake_member(3)
        guild.members.append(human)
        for _ in range(20):
            self.assertIs(GamingManager._get_random_member(guild), human)

    async def test_culpado_recusa_dm_e_servidor_so_de_bots(self):
        interaction = fake_interaction(guild_members=None)
        await self.cog.culpado.callback(self.cog, interaction)
        args, kwargs = interaction.response.send_message.await_args
        self.assertIn("dentro de um servidor", args[0])
        self.assertTrue(kwargs["ephemeral"])

        interaction = fake_interaction(
            guild_members=[fake_member(1, bot=True)]
        )
        await self.cog.culpado.callback(self.cog, interaction)
        args, _ = interaction.response.send_message.await_args
        self.assertIn("Não encontrei membros", args[0])

    async def test_culpado_aponta_membro_humano_com_acusacao_da_lista(self):
        random.seed(42)
        human = fake_member(3)
        interaction = fake_interaction(
            guild_members=[fake_member(1, bot=True), human]
        )
        await self.cog.culpado.callback(self.cog, interaction)
        embed = self.sent_embed(interaction)
        self.assertIn(human.mention, embed.description)
        self.assertTrue(
            any(s in embed.description for s in CULPADO_SITUACOES)
        )

    async def test_previsao_estavel_no_dia_para_a_mesma_pessoa(self):
        descriptions = []
        for _ in range(3):
            interaction = fake_interaction(guild_members=[])
            await self.cog.previsao.callback(self.cog, interaction)
            descriptions.append(self.sent_embed(interaction).description)
        self.assertEqual(len(set(descriptions)), 1)
        self.assertTrue(any(p in descriptions[0] for p in PREVISOES))

        interaction = fake_interaction(guild_members=None)
        await self.cog.previsao.callback(self.cog, interaction)
        args, kwargs = interaction.response.send_message.await_args
        self.assertIn("dentro de um servidor", args[0])
        self.assertTrue(kwargs["ephemeral"])

    async def test_procurado_e_julgamento_usam_textos_das_listas(self):
        random.seed(7)
        target = fake_member(9, name="*Zé*")
        interaction = fake_interaction(guild_members=[target])
        await self.cog.procurado.callback(self.cog, interaction, target)
        embed = self.sent_embed(interaction)
        # Nome escapado: markdown do apelido não vira formatação.
        self.assertIn(r"\*Zé\*", embed.description)
        self.assertTrue(any(c in embed.description for c in PROCURADO_CRIMES))

        interaction = fake_interaction(guild_members=[target])
        await self.cog.julgamento.callback(self.cog, interaction, target)
        embed = self.sent_embed(interaction)
        self.assertIn(target.mention, embed.description)
        self.assertTrue(
            any(a in embed.description for a in JULGAMENTO_ACUSACOES)
        )
        self.assertTrue(
            any(s in embed.description for s in JULGAMENTO_SENTENCAS)
        )
