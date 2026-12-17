"""Testes do Database: pragmas, schema e fragmentos."""

from support import BotTestCase


class TestDatabase(BotTestCase):
    async def test_pragmas_e_schema(self):
        async def pragma(nome):
            row = await self.db.fetch_one(f"PRAGMA {nome}")
            return row[0]

        self.assertEqual(await pragma("foreign_keys"), 1)
        self.assertEqual(await pragma("journal_mode"), "wal")
        # 1 = NORMAL (seguro com WAL, sem fsync a cada commit).
        self.assertEqual(await pragma("synchronous"), 1)
        self.assertEqual(await pragma("busy_timeout"), 5000)

        rows = await self.db.fetch_all(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
        tabelas = {row["name"] for row in rows}
        esperadas = {
            "member_xp",
            "xp_message_activity",
            "xp_channels",
            "xp_transactions",
            "fragment_wallets",
            "fragment_transactions",
            "loki_quests",
            "loki_quest_progress",
        }
        self.assertTrue(
            esperadas.issubset(tabelas),
            f"faltam tabelas: {esperadas - tabelas}",
        )

    async def test_add_fragments(self):
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id), 0
        )

        await self.db.add_fragments(
            self.guild_id, self.user_id, 30, "teste", "primeiro crédito"
        )
        await self.db.add_fragments(
            self.guild_id, self.user_id, 12, "teste", "segundo crédito"
        )
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id), 42
        )

        row = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM fragment_transactions "
            "WHERE server_id = ? AND user_id = ?",
            (self.guild_id, self.user_id),
        )
        self.assertEqual(row["total"], 2)

        # Valor não positivo é rejeitado e não mexe no saldo.
        for invalido in (0, -5):
            with self.assertRaises(ValueError):
                await self.db.add_fragments(
                    self.guild_id, self.user_id, invalido, "teste"
                )
        self.assertEqual(
            await self.db.get_fragment_balance(self.guild_id, self.user_id), 42
        )
