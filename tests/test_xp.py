"""Testes da Jornada do Caos: curva de nível e XP por mensagem."""

import unittest
from unittest.mock import patch

from support import BotTestCase

from cogs.community_manager import (
    MAX_LEVEL,
    CommunityManager,
    calculate_level,
    get_rank_name,
    rank_change,
    xp_for_next_level,
    xp_progress,
)

# Ganho fixo por mensagem: tira o sorteio do caminho e torna cada
# asserção exata.
GANHO = 20


def ganho_fixo():
    return patch(
        "cogs.community_manager.random.randint", return_value=GANHO
    )


class TestCurvaDeNivel(unittest.TestCase):
    def test_funcoes_puras_de_nivel(self):
        # Nível 1 exige 135 XP (100 + 35*1); a fronteira é exata.
        self.assertEqual(calculate_level(0), 1)
        self.assertEqual(calculate_level(134), 1)
        self.assertEqual(calculate_level(135), 2)
        self.assertEqual(calculate_level(10**9), MAX_LEVEL)

        self.assertEqual(xp_for_next_level(1), 135)
        self.assertEqual(xp_for_next_level(2), 170)
        self.assertEqual(xp_for_next_level(MAX_LEVEL), 0)

        self.assertEqual(xp_progress(0), (1, 0, 135))
        self.assertEqual(xp_progress(135), (2, 0, 170))
        self.assertEqual(xp_progress(10**9), (MAX_LEVEL, 0, 0))

        self.assertEqual(get_rank_name(1), "Mortal")
        self.assertEqual(get_rank_name(10), "Mortal")
        self.assertEqual(get_rank_name(11), "Iniciado")
        self.assertEqual(get_rank_name(MAX_LEVEL), "Aquele que Permanece")

        # Só troca de patente é grande acontecimento.
        self.assertIsNone(rank_change(1, 2))
        self.assertIsNone(rank_change(10, 10))
        mudanca = rank_change(10, 11)
        self.assertEqual(mudanca["rank"], "Iniciado")
        self.assertEqual(mudanca["level"], 11)
        self.assertEqual(rank_change(65, 66)["rank"],
                         "Aquele que Permanece")


class TestXpPorMensagem(BotTestCase):
    async def test_ganho_de_xp(self):
        cog = CommunityManager(self.bot)
        mensagem = self.make_message("o caos reina neste servidor hoje")

        with ganho_fixo():
            await cog.on_message(mensagem)

        row = await self.member_xp_row()
        self.assertIsNotNone(row)
        self.assertEqual(row["xp"], GANHO)
        self.assertEqual(row["level"], 1)

        transacoes = await self.db.fetch_all(
            "SELECT amount, source FROM xp_transactions "
            "WHERE guild_id = ? AND user_id = ?",
            (self.guild_id, self.user_id),
        )
        self.assertEqual(len(transacoes), 1)
        self.assertEqual(transacoes[0]["amount"], GANHO)
        self.assertEqual(transacoes[0]["source"], "message")

        atividade = await self.db.fetch_one(
            "SELECT daily_xp FROM xp_message_activity "
            "WHERE guild_id = ? AND user_id = ?",
            (self.guild_id, self.user_id),
        )
        self.assertEqual(atividade["daily_xp"], GANHO)

        # Sem subir de nível, nenhum aviso é enviado.
        mensagem.channel.send.assert_not_awaited()

    async def test_cooldown_cache_em_memoria(self):
        cog = CommunityManager(self.bot)

        with ganho_fixo():
            await cog.on_message(
                self.make_message("primeira mensagem valendo xp aqui")
            )
            # Retrocede o registro persistido: se a segunda mensagem
            # for barrada, foi o cache em memória, não o banco.
            await self.db.execute(
                "UPDATE xp_message_activity SET last_award_at = last_award_at - 3600 "
                "WHERE guild_id = ? AND user_id = ?",
                (self.guild_id, self.user_id),
            )
            await cog.on_message(
                self.make_message("segunda mensagem logo em seguida")
            )

        row = await self.member_xp_row()
        self.assertEqual(row["xp"], GANHO)

    async def test_cooldown_persistido_e_expiracao(self):
        with ganho_fixo():
            await CommunityManager(self.bot).on_message(
                self.make_message("mensagem antes do reinício do bot")
            )

            # Instância nova = caches vazios (como num reinício): quem
            # barra a segunda mensagem é o last_award_at persistido.
            await CommunityManager(self.bot).on_message(
                self.make_message("mensagem logo depois do reinício")
            )
            row = await self.member_xp_row()
            self.assertEqual(row["xp"], GANHO)

            # Cooldown vencido no banco + caches vazios: volta a ganhar,
            # sem precisar esperar de verdade.
            await self.db.execute(
                "UPDATE xp_message_activity SET last_award_at = last_award_at - 3600 "
                "WHERE guild_id = ? AND user_id = ?",
                (self.guild_id, self.user_id),
            )
            await CommunityManager(self.bot).on_message(
                self.make_message("mensagem depois do cooldown vencer")
            )

        row = await self.member_xp_row()
        self.assertEqual(row["xp"], 2 * GANHO)

    async def test_level_up_sem_patente_nao_avisa(self):
        # 120 XP + ganho de 20 = 140, cruzando os 135 do nível 2.
        # Mesma patente (Mortal): silêncio total, decisão do Yuri.
        await self.db.execute(
            "INSERT INTO member_xp (guild_id, user_id, xp, level) "
            "VALUES (?, ?, 120, 1)",
            (self.guild_id, self.user_id),
        )
        cog = CommunityManager(self.bot)
        mensagem = self.make_message("quase subindo de nível agora mesmo")

        with ganho_fixo():
            await cog.on_message(mensagem)

        row = await self.member_xp_row()
        self.assertEqual(row["xp"], 140)
        self.assertEqual(row["level"], 2)
        mensagem.channel.send.assert_not_awaited()

    async def test_troca_de_patente_avisa_e_fica(self):
        # Nível 11 exige 2.925 XP acumulados: 2.910 + 20 cruza
        # Mortal -> Iniciado. Avisa uma vez, sem delete_after:
        # grande acontecimento não some em 20 segundos.
        await self.db.execute(
            "INSERT INTO member_xp (guild_id, user_id, xp, level) "
            "VALUES (?, ?, 2910, 10)",
            (self.guild_id, self.user_id),
        )
        cog = CommunityManager(self.bot)
        mensagem = self.make_message("cruzando para uma nova patente")

        with ganho_fixo():
            await cog.on_message(mensagem)

        row = await self.member_xp_row()
        self.assertEqual(row["level"], 11)
        mensagem.channel.send.assert_awaited_once()
        kwargs = mensagem.channel.send.await_args.kwargs
        self.assertNotIn("delete_after", kwargs)
        embed = kwargs["embed"]
        self.assertIn("nível 11", embed.description)
        self.assertIn("Iniciado", embed.description)

if __name__ == "__main__":
    unittest.main()
