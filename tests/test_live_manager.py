"""Testes do Live Manager sobre o banco compartilhado (bot.db).

Os comandos de adicionar/remover/configurar são slash-only (exigem
``discord.Interaction``), então o fluxo é coberto no nível mais baixo
acessível sem Interaction: as mesmas queries que os comandos executam,
via ``bot.db``, mais os métodos reais do cog que não dependem de
Interaction (``get_default_settings``, ``update_last_live``,
``streamer_autocomplete``, ``check_streamer`` com a stream já pronta
e o ciclo do ``monitor_lives`` em lote, com a Twitch stubada no
nível do ``request`` para o ``get_streams`` real rodar).

O cog é instanciado direto, sem ``cog_load``: o loop de monitoramento
não inicia e nenhuma chamada de rede acontece. As credenciais da
Twitch são valores dummy via patch de ``os.environ``; o ``.env`` real
não é lido.
"""

import os
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from support import BotTestCase

from cogs.live_manager import LiveManager

ENV_DUMMY = {
    "TWITCH_CLIENT_ID": "dummy-client-id",
    "TWITCH_CLIENT_SECRET": "dummy-client-secret",
    "LIVE_CHECK_INTERVAL": "60",
}

INSERT_STREAMER = """
    INSERT INTO tracked_streamers (
        guild_id, platform, username, display_name,
        alert_channel_id, alert_role_id, enabled, last_live_id
    )
    VALUES (?, 'twitch', ?, ?, ?, ?, 1, NULL)
"""

DELETE_STREAMER = """
    DELETE FROM tracked_streamers
    WHERE guild_id = ? AND platform = 'twitch' AND username = ?
"""


class LiveManagerTestCase(BotTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.bot.get_guild = lambda guild_id: SimpleNamespace(
            id=guild_id, get_channel=lambda channel_id: None
        )
        with patch.dict(os.environ, ENV_DUMMY):
            self.cog = LiveManager(self.bot)

    async def add_streamer(self, username="streamer_teste", **kwargs):
        """Mesma query do comando /live adicionar."""
        return await self.db.execute(
            INSERT_STREAMER,
            (
                self.guild_id,
                username,
                kwargs.get("display_name", "Streamer Teste"),
                kwargs.get("alert_channel_id"),
                kwargs.get("alert_role_id"),
            ),
        )

    async def streamer_row(self, username="streamer_teste"):
        return await self.db.fetch_one(
            "SELECT * FROM tracked_streamers "
            "WHERE guild_id = ? AND platform = 'twitch' AND username = ?",
            (self.guild_id, username),
        )


class TestExecuteRowcountERollback(LiveManagerTestCase):
    async def test_execute_retorna_rowcount(self):
        self.assertEqual(await self.add_streamer(), 1)

        # UPDATE existente = 1, inexistente = 0.
        self.assertEqual(
            await self.db.execute(
                "UPDATE tracked_streamers SET display_name = ? "
                "WHERE guild_id = ? AND username = ?",
                ("Novo Nome", self.guild_id, "streamer_teste"),
            ),
            1,
        )
        self.assertEqual(
            await self.db.execute(
                "UPDATE tracked_streamers SET display_name = ? "
                "WHERE guild_id = ? AND username = ?",
                ("Novo Nome", self.guild_id, "ninguem"),
            ),
            0,
        )

        # DELETE existente = 1 (é o que o /live remover lê), de novo = 0.
        self.assertEqual(
            await self.db.execute(
                DELETE_STREAMER, (self.guild_id, "streamer_teste")
            ),
            1,
        )
        self.assertEqual(
            await self.db.execute(
                DELETE_STREAMER, (self.guild_id, "streamer_teste")
            ),
            0,
        )

    async def test_insert_duplicado_faz_rollback_e_banco_segue_usavel(self):
        await self.add_streamer()

        with self.assertRaises(sqlite3.IntegrityError):
            await self.add_streamer()

        # Sem rollback na conexão compartilhada, a transação ficaria
        # aberta; a escrita seguinte tem que funcionar normalmente.
        self.assertEqual(await self.add_streamer("outro_streamer"), 1)
        row = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM tracked_streamers "
            "WHERE guild_id = ?",
            (self.guild_id,),
        )
        self.assertEqual(row["total"], 2)


class TestFluxoStreamer(LiveManagerTestCase):
    async def test_cog_sem_conexao_propria(self):
        # Regressão do lote 3: nada de db_path/ensure_tables próprios.
        self.assertFalse(hasattr(self.cog, "db_path"))
        self.assertFalse(hasattr(self.cog, "ensure_tables"))

    async def test_adicionar_listar_autocomplete_e_remover(self):
        await self.add_streamer()
        await self.add_streamer("segundo", display_name="Segundo")

        # Mesma query do /live listar.
        streamers = await self.db.fetch_all(
            "SELECT username, display_name, enabled "
            "FROM tracked_streamers "
            "WHERE guild_id = ? AND platform = 'twitch' "
            "ORDER BY username",
            (self.guild_id,),
        )
        self.assertEqual(
            [row["username"] for row in streamers],
            ["segundo", "streamer_teste"],
        )

        # Autocomplete real do cog (só lê interaction.guild_id).
        choices = await self.cog.streamer_autocomplete(
            SimpleNamespace(guild_id=self.guild_id), "stream"
        )
        self.assertEqual([choice.value for choice in choices],
                         ["streamer_teste"])

        removed = await self.db.execute(
            DELETE_STREAMER, (self.guild_id, "streamer_teste")
        )
        self.assertEqual(removed, 1)
        self.assertIsNone(await self.streamer_row())

    async def test_configurar_e_get_default_settings(self):
        self.assertIsNone(await self.cog.get_default_settings(self.guild_id))

        # Mesma query (upsert) do /live configurar, duas vezes.
        for channel_id, role_id in ((self.channel_id, 444_000_444),
                                    (555_000_555, None)):
            await self.db.execute(
                """
                INSERT INTO guild_settings (
                    guild_id, live_alert_channel_id, live_alert_role_id
                )
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    live_alert_channel_id = excluded.live_alert_channel_id,
                    live_alert_role_id = excluded.live_alert_role_id
                """,
                (self.guild_id, channel_id, role_id),
            )

        settings = await self.cog.get_default_settings(self.guild_id)
        self.assertEqual(settings["live_alert_channel_id"], 555_000_555)
        self.assertIsNone(settings["live_alert_role_id"])

    async def test_check_streamer_offline_limpa_last_live(self):
        await self.add_streamer()
        await self.cog.update_last_live(
            self.guild_id, "twitch", "streamer_teste", "live-123"
        )
        row = await self.streamer_row()
        self.assertEqual(row["last_live_id"], "live-123")

        # Stream pronta (None = offline): libera a próxima
        # notificação sem consultar a Twitch de novo.
        self.cog.twitch.get_stream = AsyncMock()
        await self.cog.check_streamer(row, None)
        self.cog.twitch.get_stream.assert_not_awaited()

        row = await self.streamer_row()
        self.assertIsNone(row["last_live_id"])

    async def test_check_streamer_mesma_live_nao_reanuncia(self):
        await self.add_streamer(alert_channel_id=self.channel_id)
        await self.cog.update_last_live(
            self.guild_id, "twitch", "streamer_teste", "live-123"
        )
        row = await self.streamer_row()

        channel = SimpleNamespace(send=AsyncMock())
        self.bot.get_guild = lambda guild_id: SimpleNamespace(
            id=guild_id, get_channel=lambda channel_id: channel
        )
        await self.cog.check_streamer(row, {
            "id": "live-123",
            "user_name": "Streamer Teste",
            "user_login": "streamer_teste",
            "title": "Live",
            "game_name": "Jogo",
            "viewer_count": 1,
            "thumbnail_url": None,
        })
        channel.send.assert_not_awaited()


def stream_payload(login, live_id):
    """Stream no formato da Helix. ``user_login`` volta capitalizado
    de propósito: a normalização de caixa dos dois lados é parte do
    comportamento testado."""
    return {
        "id": live_id,
        "user_name": login,
        "user_login": login.capitalize(),
        "title": "Live de teste",
        "game_name": "Jogo",
        "viewer_count": 7,
        "thumbnail_url": None,
    }


class TestGetStreamsBatch(LiveManagerTestCase):
    """get_streams real, com o request monkeypatchado capturando os
    params (sem rede)."""

    def stub_request(self, online=None):
        """online: dict login_lower -> live_id; None = todos online."""
        self.requests = []

        async def fake_request(endpoint, params=None):
            self.requests.append((endpoint, params))
            logins = [v for k, v in params if k == "user_login"]
            if online is None:
                data = [stream_payload(u, f"live-{u}") for u in logins]
            else:
                data = [
                    stream_payload(u, online[u])
                    for u in logins if u in online
                ]
            return {"data": data}

        self.cog.twitch.request = fake_request

    async def test_chunking_e_first_100(self):
        casos = [
            (0, []),
            (1, [1]),
            (100, [100]),
            (101, [100, 1]),
            (250, [100, 100, 50]),
        ]
        for total, tamanhos in casos:
            with self.subTest(total=total):
                self.stub_request()
                logins = [f"user{i:03d}" for i in range(total)]
                result = await self.cog.twitch.get_streams(logins)

                self.assertEqual(len(self.requests), len(tamanhos))
                self.assertEqual(len(result), total)
                for (endpoint, params), tamanho in zip(
                        self.requests, tamanhos):
                    self.assertEqual(endpoint, "streams")
                    # Lista de tuplas com chaves repetidas — dict com
                    # lista não codificaria isso no aiohttp/yarl.
                    self.assertIsInstance(params, list)
                    self.assertTrue(
                        all(isinstance(p, tuple) for p in params))
                    user_logins = [v for k, v in params
                                   if k == "user_login"]
                    self.assertEqual(len(user_logins), tamanho)
                    # first=100 indispensável (sem ele a Helix corta
                    # em 20 e o resto pareceria offline).
                    self.assertIn(("first", 100), params)
                # Nenhum login perdido nem duplicado entre os lotes.
                pedidos = [v for _, params in self.requests
                           for k, v in params if k == "user_login"]
                self.assertEqual(pedidos, logins)

    async def test_dedupe_case_insensitive_e_caixa_do_payload(self):
        self.stub_request()
        result = await self.cog.twitch.get_streams(
            ["Foo", "FOO", "foo", "Bar", "bar"]
        )

        self.assertEqual(len(self.requests), 1)
        _, params = self.requests[0]
        self.assertEqual(
            [v for k, v in params if k == "user_login"],
            ["foo", "bar"],
        )
        # Payload volta com user_login capitalizado; a chave do
        # dict é sempre lowercase.
        self.assertEqual(sorted(result), ["bar", "foo"])

    async def test_login_ausente_no_data_e_offline(self):
        # Inválido/renomeado/offline: simplesmente não vem no data.
        self.stub_request(online={"online_um": "live-1"})
        result = await self.cog.twitch.get_streams(
            ["online_um", "offline_um", "renomeado"]
        )
        self.assertEqual(sorted(result), ["online_um"])
        self.assertEqual(result["online_um"]["id"], "live-1")


class TestMonitorLivesBatch(LiveManagerTestCase):
    """Ciclo completo do monitor (monitor_lives.coro) com Twitch
    stubada no request: o get_streams real monta os lotes."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.channels = {}
        self.bot.get_guild = lambda guild_id: SimpleNamespace(
            id=guild_id,
            get_channel=lambda channel_id: self.channels.get(guild_id),
        )
        self.requests = []

    def make_channel(self, guild_id=None):
        channel = SimpleNamespace(send=AsyncMock())
        self.channels[self.guild_id if guild_id is None else guild_id] \
            = channel
        return channel

    async def add_streamer_guild(self, guild_id, username):
        return await self.db.execute(
            INSERT_STREAMER,
            (guild_id, username, username, self.channel_id, None),
        )

    async def row(self, guild_id, username):
        return await self.db.fetch_one(
            "SELECT * FROM tracked_streamers "
            "WHERE guild_id = ? AND platform = 'twitch' AND username = ?",
            (guild_id, username),
        )

    def stub_twitch(self, online, fail_if_contains=None):
        """online: dict login_lower -> live_id. Se fail_if_contains
        estiver entre os user_login do lote, o lote levanta erro
        (simula 429/500/timeout da Helix)."""
        self.requests = []

        async def fake_request(endpoint, params=None):
            self.requests.append((endpoint, params))
            logins = [v for k, v in params if k == "user_login"]
            if fail_if_contains is not None \
                    and fail_if_contains in logins:
                raise RuntimeError("Erro na API Twitch: HTTP 500")
            return {"data": [
                stream_payload(u, online[u])
                for u in logins if u in online
            ]}

        self.cog.twitch.request = fake_request

    async def run_cycle(self):
        await self.cog.monitor_lives.coro(self.cog)

    async def test_live_nova_anuncia_grava_e_nao_reanuncia(self):
        channel = self.make_channel()
        await self.add_streamer(alert_channel_id=self.channel_id)
        self.stub_twitch({"streamer_teste": "live-1"})

        await self.run_cycle()
        channel.send.assert_awaited_once()
        row = await self.streamer_row()
        self.assertEqual(row["last_live_id"], "live-1")

        # Mesmo id no ciclo seguinte: silêncio.
        await self.run_cycle()
        channel.send.assert_awaited_once()
        row = await self.streamer_row()
        self.assertEqual(row["last_live_id"], "live-1")

    async def test_offline_limpa_last_live_sem_enviar(self):
        channel = self.make_channel()
        await self.add_streamer(alert_channel_id=self.channel_id)
        await self.cog.update_last_live(
            self.guild_id, "twitch", "streamer_teste", "live-velha"
        )
        self.stub_twitch({})

        await self.run_cycle()
        channel.send.assert_not_awaited()
        row = await self.streamer_row()
        self.assertIsNone(row["last_live_id"])

    async def test_mesmo_username_duas_guilds_um_login_dois_envios(self):
        outra_guild = 999_000_999
        canal_a = self.make_channel()
        canal_b = self.make_channel(outra_guild)
        await self.add_streamer(alert_channel_id=self.channel_id)
        await self.add_streamer_guild(outra_guild, "streamer_teste")
        self.stub_twitch({"streamer_teste": "live-1"})

        await self.run_cycle()

        # Uma requisição, um único user_login para o streamer.
        self.assertEqual(len(self.requests), 1)
        _, params = self.requests[0]
        self.assertEqual(
            [v for k, v in params if k == "user_login"],
            ["streamer_teste"],
        )
        # Mas o anúncio sai nas duas guilds e grava nas duas linhas.
        canal_a.send.assert_awaited_once()
        canal_b.send.assert_awaited_once()
        for guild_id in (self.guild_id, outra_guild):
            row = await self.row(guild_id, "streamer_teste")
            self.assertEqual(row["last_live_id"], "live-1")

    async def test_mais_de_20_online_todos_processados(self):
        # Regressão do first=100: sem ele só 20 voltariam e o resto
        # pareceria offline.
        channel = self.make_channel()
        online = {}
        for i in range(25):
            username = f"streamer{i:02d}"
            await self.add_streamer_guild(self.guild_id, username)
            online[username] = f"live-{i}"
        self.stub_twitch(online)

        await self.run_cycle()

        self.assertEqual(len(self.requests), 1)
        _, params = self.requests[0]
        self.assertIn(("first", 100), params)
        self.assertEqual(channel.send.await_count, 25)
        for username, live_id in online.items():
            row = await self.row(self.guild_id, username)
            self.assertEqual(row["last_live_id"], live_id)

    async def test_username_com_caixa_mista_casa_com_payload(self):
        channel = self.make_channel()
        await self.add_streamer_guild(self.guild_id, "Streamer_Misto")
        self.stub_twitch({"streamer_misto": "live-9"})

        await self.run_cycle()

        _, params = self.requests[0]
        self.assertEqual(
            [v for k, v in params if k == "user_login"],
            ["streamer_misto"],
        )
        channel.send.assert_awaited_once()
        row = await self.row(self.guild_id, "Streamer_Misto")
        self.assertEqual(row["last_live_id"], "live-9")

    async def test_lote_que_falha_nao_altera_nada_nem_envia(self):
        # CRÍTICO: falha do lote não é "todo mundo offline". Quem
        # tinha last_live_id mantém (senão reanuncia no próximo
        # ciclo) e quem não tinha continua sem anúncio.
        channel = self.make_channel()
        await self.add_streamer(alert_channel_id=self.channel_id)
        await self.add_streamer_guild(self.guild_id, "segundo")
        await self.cog.update_last_live(
            self.guild_id, "twitch", "streamer_teste", "live-atual"
        )
        self.stub_twitch(
            {"streamer_teste": "live-atual", "segundo": "live-2"},
            fail_if_contains="streamer_teste",
        )

        with self.assertLogs("cogs.live_manager", level="ERROR"):
            await self.run_cycle()

        channel.send.assert_not_awaited()
        row = await self.streamer_row()
        self.assertEqual(row["last_live_id"], "live-atual")
        row = await self.row(self.guild_id, "segundo")
        self.assertIsNone(row["last_live_id"])

    async def test_falha_num_lote_nao_impede_o_proximo(self):
        # 101 streamers = 2 lotes. O primeiro lote falha: suas 100
        # linhas ficam intactas; o segundo lote processa normal.
        channel = self.make_channel()
        online = {}
        for i in range(101):
            username = f"user{i:03d}"
            await self.add_streamer_guild(self.guild_id, username)
            online[username] = f"live-{i}"
        await self.db.execute(
            "UPDATE tracked_streamers SET last_live_id = 'preservar'"
        )
        self.stub_twitch(online, fail_if_contains="user000")

        with self.assertLogs("cogs.live_manager", level="ERROR"):
            await self.run_cycle()

        self.assertEqual(len(self.requests), 2)
        channel.send.assert_awaited_once()
        row = await self.row(self.guild_id, "user000")
        self.assertEqual(row["last_live_id"], "preservar")
        row = await self.row(self.guild_id, "user099")
        self.assertEqual(row["last_live_id"], "preservar")
        row = await self.row(self.guild_id, "user100")
        self.assertEqual(row["last_live_id"], "live-100")


class TestIndiceRanking(LiveManagerTestCase):
    async def test_indice_existe_e_ranking_sem_temp_btree(self):
        row = await self.db.fetch_one(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'index' AND name = 'idx_member_xp_ranking'"
        )
        self.assertIsNotNone(row)

        for user_id, xp in ((1, 300), (2, 100), (3, 200)):
            await self.db.execute(
                "INSERT INTO member_xp (guild_id, user_id, xp, level) "
                "VALUES (?, ?, ?, 1)",
                (self.guild_id, user_id, xp),
            )

        # Consulta exata do ranking do community_manager.
        plan = await self.db.fetch_all(
            "EXPLAIN QUERY PLAN "
            "SELECT user_id, xp, level FROM member_xp "
            "WHERE guild_id = ? ORDER BY xp DESC LIMIT 10",
            (self.guild_id,),
        )
        detalhes = " | ".join(row["detail"] for row in plan)
        self.assertIn("idx_member_xp_ranking", detalhes)
        self.assertNotIn("TEMP B-TREE", detalhes)


if __name__ == "__main__":
    unittest.main()
