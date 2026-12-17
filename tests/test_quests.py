"""Testes das missões diárias/semanais: progresso e resgate automático."""

import asyncio
import unittest
from datetime import date, timedelta

from support import BotTestCase

from cogs.quest_manager import QuestManager


class TestMissoes(BotTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.cog = QuestManager(self.bot)
        await self.cog.seed_quests(self.guild_id)

    async def progress_row(self, quest_key, period_type, user_id=None):
        return await self.db.fetch_one(
            "SELECT progress, completed, claimed, completed_at "
            "FROM loki_quest_progress "
            "WHERE guild_id = ? AND user_id = ? AND quest_key = ? "
            "AND period_start = ?",
            (
                self.guild_id,
                self.user_id if user_id is None else user_id,
                quest_key,
                self.cog.get_period_start(period_type),
            ),
        )

    async def test_seed_idempotente_e_progresso(self):
        # Seed repetido não duplica: continuam 6 missões (3+3).
        await self.cog.seed_quests(self.guild_id)
        await self.cog.seed_quests(self.guild_id)
        row = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM loki_quests WHERE guild_id = ?",
            (self.guild_id,),
        )
        self.assertEqual(row["total"], 6)

        # Períodos: formato ISO; o semanal começa numa segunda-feira
        # e cobre o dia atual (sem fixar nenhuma data no teste).
        diaria = date.fromisoformat(self.cog.get_period_start("daily"))
        semanal = date.fromisoformat(self.cog.get_period_start("weekly"))
        self.assertEqual(semanal.weekday(), 0)
        self.assertTrue(0 <= (diaria - semanal).days <= 6)

        # Progresso parcial avança diária e semanal juntas, sem pagar.
        paid, _rank_up = await self.cog.update_progress(
            self.guild_id, self.user_id, "message", 3
        )
        self.assertEqual(paid, [])
        diaria_row = await self.progress_row("daily_messages", "daily")
        self.assertEqual(diaria_row["progress"], 3)
        self.assertEqual(diaria_row["completed"], 0)
        self.assertIsNone(diaria_row["completed_at"])
        semanal_row = await self.progress_row("weekly_messages", "weekly")
        self.assertEqual(semanal_row["progress"], 3)

        # Estourar a meta: progresso trava no alvo (cap), conclui e
        # o resgate automático paga na hora (com cascata, ver teste
        # dedicado). Semanal continua em andamento.
        paid, _rank_up = await self.cog.update_progress(
            self.guild_id, self.user_id, "message", 50
        )
        self.assertIn(
            "daily_messages", [item["quest_key"] for item in paid]
        )
        diaria_row = await self.progress_row("daily_messages", "daily")
        self.assertEqual(diaria_row["progress"], 10)
        self.assertEqual(diaria_row["completed"], 1)
        self.assertEqual(diaria_row["claimed"], 1)
        self.assertIsNotNone(diaria_row["completed_at"])
        concluida_em = diaria_row["completed_at"]
        semanal_row = await self.progress_row("weekly_messages", "weekly")
        self.assertEqual(semanal_row["progress"], 53)
        self.assertEqual(semanal_row["completed"], 0)

        # Repetir depois de concluída (cache limpo, para forçar a ida
        # ao banco) não passa do alvo, não reescreve o completed_at
        # e não paga de novo.
        saldo_antes = await self.db.get_fragment_balance(
            self.guild_id, self.user_id
        )
        self.cog._completed_cache.clear()
        paid, _rank_up = await self.cog.update_progress(
            self.guild_id, self.user_id, "message", 5
        )
        self.assertEqual(paid, [])
        diaria_row = await self.progress_row("daily_messages", "daily")
        self.assertEqual(diaria_row["progress"], 10)
        self.assertEqual(diaria_row["completed_at"], concluida_em)
        semanal_row = await self.progress_row("weekly_messages", "weekly")
        self.assertEqual(semanal_row["progress"], 58)
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id),
            saldo_antes,
        )

    async def test_resgate_automatico_com_cascata(self):
        # daily_messages: alvo 10, recompensa 100 XP + 10 frag.
        # Ao concluir, paga sozinha; o XP da recompensa conclui a
        # Energia Caótica (daily_xp, alvo 50, 75 XP + 10 frag), que
        # também é paga na mesma operação. Total: 175 XP, 20 frag.
        # XP de mensagem não entra aqui: só XP de recompensa.
        paid, _rank_up = await self.cog.update_progress(
            self.guild_id, self.user_id, "message", 10
        )
        self.assertEqual(
            [item["quest_key"] for item in paid],
            ["daily_messages", "daily_xp"],
        )
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id),
            20,
        )
        row = await self.member_xp_row()
        self.assertEqual(row["xp"], 175)

        xp_diaria = await self.progress_row("daily_xp", "daily")
        self.assertEqual(xp_diaria["progress"], 50)
        self.assertEqual(xp_diaria["completed"], 1)
        self.assertEqual(xp_diaria["claimed"], 1)
        # Semanal de XP acumulou as duas recompensas: 100 + 75.
        xp_semanal = await self.progress_row("weekly_xp", "weekly")
        self.assertEqual(xp_semanal["progress"], 175)
        self.assertEqual(xp_semanal["completed"], 0)

        # Resgate manual depois do automático é recusado, sem pagar.
        ok, msg = await self.cog.claim_quest(
            self.guild_id, self.user_id, "daily_messages"
        )
        self.assertFalse(ok)
        self.assertIn("já resgatou", msg)
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id),
            20,
        )
        row = await self.member_xp_row()
        self.assertEqual(row["xp"], 175)

        # Missão incompleta continua sem pagar pelo manual.
        await self.cog.get_quests(self.guild_id, self.user_id, "daily")
        ok, msg = await self.cog.claim_quest(
            self.guild_id, self.user_id, "daily_commands"
        )
        self.assertFalse(ok)
        self.assertEqual(msg, "Você ainda não concluiu essa missão.")

    async def test_conclusao_concorrente_paga_uma_vez(self):
        # Dois avanços concorrentes que concluem a missão: o
        # resgate automático paga uma vez só (trava + UPDATE
        # condicional), incluindo a cascata.
        resultados = await asyncio.gather(
            self.cog.update_progress(
                self.guild_id, self.user_id, "message", 10
            ),
            self.cog.update_progress(
                self.guild_id, self.user_id, "message", 10
            ),
        )
        pagas = [
            item["quest_key"]
            for paid, _rank_up in resultados
            for item in paid
        ]
        self.assertEqual(sorted(pagas), ["daily_messages", "daily_xp"])
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id),
            20,
        )
        row = await self.member_xp_row()
        self.assertEqual(row["xp"], 175)
        row = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM xp_transactions "
            "WHERE guild_id = ? AND user_id = ? AND source = 'quest'",
            (self.guild_id, self.user_id),
        )
        self.assertEqual(row["total"], 2)

    async def test_claim_manual_concorrente_nao_paga_em_dobro(self):
        """Reserva manual: dois resgates concorrentes pagam uma vez.

        Simula missão concluída antes do resgate automático existir
        (completed=1, claimed=0 gravados direto). A barreira segura
        os dois claims na porta da trava do banco e só libera
        quando ambos chegaram.
        """
        await self.cog.get_quests(self.guild_id, self.user_id, "daily")
        await self.db.execute(
            "UPDATE loki_quest_progress SET progress = 10, "
            "completed = 1 WHERE guild_id = ? AND user_id = ? "
            "AND quest_key = 'daily_messages' AND period_start = ?",
            (
                self.guild_id,
                self.user_id,
                self.cog.get_period_start("daily"),
            ),
        )

        trava_original = self.db.lock
        chegaram = 0
        liberar = asyncio.Event()

        class TravaComBarreira:
            async def __aenter__(self):
                nonlocal chegaram
                chegaram += 1
                if chegaram >= 2:
                    liberar.set()
                await liberar.wait()
                await trava_original.acquire()
                return self

            async def __aexit__(self, *exc):
                trava_original.release()
                return False

        self.db.lock = TravaComBarreira()
        try:
            resultados = await asyncio.gather(
                self.cog.claim_quest(
                    self.guild_id, self.user_id, "daily_messages"
                ),
                self.cog.claim_quest(
                    self.guild_id, self.user_id, "daily_messages"
                ),
            )
        finally:
            self.db.lock = trava_original

        # Só um vence; com a cascata, o total é 175 XP + 20 frag,
        # pagos uma única vez.
        self.assertEqual([ok for ok, _ in resultados].count(True), 1)
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id),
            20,
        )
        row = await self.member_xp_row()
        self.assertEqual(row["xp"], 175)
        row = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM fragment_transactions "
            "WHERE server_id = ? AND user_id = ? "
            "AND transaction_type = 'quest_reward'",
            (self.guild_id, self.user_id),
        )
        self.assertEqual(row["total"], 2)

    async def test_varredura_paga_atual_e_ignora_expirado(self):
        # Concluída não resgatada de hoje (pré-automático) é paga
        # pela varredura, com cascata; a de ontem, expirada, não.
        await self.cog.get_quests(self.guild_id, self.user_id, "daily")
        hoje = self.cog.get_period_start("daily")
        ontem = (
            date.fromisoformat(hoje) - timedelta(days=1)
        ).isoformat()
        await self.db.execute(
            "UPDATE loki_quest_progress SET progress = 3, "
            "completed = 1 WHERE guild_id = ? AND user_id = ? "
            "AND quest_key = 'daily_commands' AND period_start = ?",
            (self.guild_id, self.user_id, hoje),
        )
        await self.db.execute(
            "INSERT INTO loki_quest_progress (guild_id, user_id, "
            "quest_key, period_start, progress, completed, claimed) "
            "VALUES (?, ?, 'daily_messages', ?, 10, 1, 0)",
            (self.guild_id, self.user_id, ontem),
        )

        paid = await self.cog.sweep_unclaimed(self.guild_id)
        # daily_commands (100 XP) conclui a Energia Caótica (75 XP)
        # em cascata; a expirada fica de fora.
        self.assertEqual(
            sorted(item["quest_key"] for item in paid),
            ["daily_commands", "daily_xp"],
        )
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id),
            25,
        )
        row = await self.member_xp_row()
        self.assertEqual(row["xp"], 175)

        expirada = await self.db.fetch_one(
            "SELECT claimed FROM loki_quest_progress "
            "WHERE guild_id = ? AND user_id = ? "
            "AND quest_key = 'daily_messages' AND period_start = ?",
            (self.guild_id, self.user_id, ontem),
        )
        self.assertEqual(expirada["claimed"], 0)

        # Varredura de novo é idempotente: nada mais é pago.
        paid = await self.cog.sweep_unclaimed(self.guild_id)
        self.assertEqual(paid, [])
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id),
            25,
        )

    async def test_diaria_concluida_paga_em_silencio(self):
        # Decisão do Yuri: diária não avisa no canal, só paga.
        await self.cog.update_progress(
            self.guild_id, self.user_id, "message", 9
        )
        message = self.make_message("mais uma mensagem válida aqui")
        await self.cog.on_message(message)
        message.channel.send.assert_not_awaited()
        diaria = await self.progress_row("daily_messages", "daily")
        self.assertEqual(diaria["completed"], 1)
        self.assertEqual(diaria["claimed"], 1)

    async def test_semanal_concluida_avisa_no_canal(self):
        await self.cog.update_progress(
            self.guild_id, self.user_id, "message", 99
        )
        message = self.make_message("a centésima mensagem da semana")
        await self.cog.on_message(message)
        message.channel.send.assert_awaited_once()
        texto = message.channel.send.await_args.args[0]
        self.assertIn("missão semanal concluída", texto)
        self.assertIn("Figura Conhecida", texto)
        self.assertIn("automaticamente", texto)

    async def test_cascata_com_semanal_avisa_uma_vez(self):
        # Semanal de XP a 100 XP do alvo; fechar a diária de
        # comandos paga 100 XP, a cascata fecha a Ascensão e o
        # aviso sai uma vez só, destacando a semanal e o total.
        await self.cog.get_quests(self.guild_id, self.user_id, "daily")
        await self.cog.get_quests(self.guild_id, self.user_id, "weekly")
        await self.db.execute(
            "UPDATE loki_quest_progress SET progress = 2 "
            "WHERE guild_id = ? AND user_id = ? "
            "AND quest_key = 'daily_commands' AND period_start = ?",
            (
                self.guild_id,
                self.user_id,
                self.cog.get_period_start("daily"),
            ),
        )
        await self.db.execute(
            "UPDATE loki_quest_progress SET progress = 400 "
            "WHERE guild_id = ? AND user_id = ? "
            "AND quest_key = 'weekly_xp' AND period_start = ?",
            (
                self.guild_id,
                self.user_id,
                self.cog.get_period_start("weekly"),
            ),
        )
        # XP perto da fronteira do nível 11 (2.925): as
        # recompensas (diária 100 + Energia 75 + Ascensão 350)
        # cruzam Mortal -> Iniciado junto com a semanal, e o
        # aviso sai combinado, uma mensagem só.
        await self.db.execute(
            "INSERT INTO member_xp (guild_id, user_id, xp, level) "
            "VALUES (?, ?, 2850, 10)",
            (self.guild_id, self.user_id),
        )
        message = self.make_message("fechando a diária de comandos")
        paid, rank_up = await self.cog.update_progress(
            self.guild_id, self.user_id, "command", 1
        )
        self.assertIsNotNone(rank_up)
        self.assertEqual(rank_up["rank"], "Iniciado")
        await self.cog._notify_paid(
            message.channel, message.author.mention, paid, rank_up
        )
        message.channel.send.assert_awaited_once()
        texto = message.channel.send.await_args.args[0]
        self.assertIn("Ascensão do Caos", texto)
        self.assertIn("Total pago agora", texto)
        self.assertIn("Iniciado", texto)
        semanal = await self.progress_row("weekly_xp", "weekly")
        self.assertEqual(semanal["completed"], 1)
        self.assertEqual(semanal["claimed"], 1)


    async def test_patente_via_quest_diaria_avisa(self):
        # Sem semanal envolvida: diária paga em silêncio, mas se a
        # recompensa cruza a patente (Mortal -> Iniciado no nível
        # 11, 2.925 XP), o canal é avisado uma vez.
        await self.db.execute(
            "INSERT INTO member_xp (guild_id, user_id, xp, level) "
            "VALUES (?, ?, 2850, 10)",
            (self.guild_id, self.user_id),
        )
        await self.cog.update_progress(
            self.guild_id, self.user_id, "message", 9
        )
        message = self.make_message("a décima mensagem do dia")
        await self.cog.on_message(message)
        message.channel.send.assert_awaited_once()
        texto = message.channel.send.await_args.args[0]
        self.assertIn("Iniciado", texto)
        self.assertIn("nível 11", texto)
        self.assertNotIn("semanal", texto)
        row = await self.member_xp_row()
        self.assertEqual(row["level"], 11)


if __name__ == "__main__":
    unittest.main()
