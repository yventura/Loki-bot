"""Testes do protótipo de RPG: mesas, vagas, regras e dados."""

import random
import unittest

from support import BotTestCase

from cogs.rpg_manager import RpgError, RpgManager, roll_d20

HOST = 1001
PLAYER2 = 1002
PLAYER3 = 1003
PLAYER4 = 1004


class TestRpgMesas(BotTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.cog = RpgManager(self.bot)
        await self.cog.create_tables()

    async def test_criar_mesa_host_entra_e_uma_mesa_por_jogador(self):
        table_id = await self.cog.create_table_record(
            self.guild_id, HOST, "oneshot", 4)
        table = await self.cog.get_table(table_id)
        self.assertEqual(table["status"], "lobby")
        players = await self.cog.get_players(table_id)
        self.assertEqual([p["user_id"] for p in players], [HOST])
        with self.assertRaises(RpgError):
            await self.cog.create_table_record(
                self.guild_id, HOST, "campanha", 6)

    async def test_validacoes_de_criacao(self):
        with self.assertRaises(RpgError):
            await self.cog.create_table_record(
                self.guild_id, HOST, "inexistente", 4)
        with self.assertRaises(RpgError):
            await self.cog.create_table_record(
                self.guild_id, HOST, "oneshot", 7)
        # Campanha exige mínimo de 3 vagas.
        with self.assertRaises(RpgError):
            await self.cog.create_table_record(
                self.guild_id, HOST, "campanha", 2)

    async def test_lotacao_e_um_jogador_uma_mesa(self):
        table_id = await self.cog.create_table_record(
            self.guild_id, HOST, "oneshot", 2)
        await self.cog.join_table(self.guild_id, table_id, PLAYER2)
        with self.assertRaises(RpgError):  # lotada
            await self.cog.join_table(self.guild_id, table_id, PLAYER3)
        with self.assertRaises(RpgError):  # já está na mesa
            await self.cog.join_table(self.guild_id, table_id, PLAYER2)
        other = await self.cog.create_table_record(
            self.guild_id, PLAYER4, "oneshot", 4)
        with self.assertRaises(RpgError):  # já está em outra mesa ativa
            await self.cog.join_table(self.guild_id, other, PLAYER2)

    async def test_sair_libera_vaga_e_host_nao_sai(self):
        table_id = await self.cog.create_table_record(
            self.guild_id, HOST, "oneshot", 2)
        await self.cog.join_table(self.guild_id, table_id, PLAYER2)
        with self.assertRaises(RpgError):
            await self.cog.leave_table(self.guild_id, HOST)
        await self.cog.leave_table(self.guild_id, PLAYER2)
        self.assertEqual(len(await self.cog.get_players(table_id)), 1)
        await self.cog.join_table(self.guild_id, table_id, PLAYER3)
        self.assertEqual(len(await self.cog.get_players(table_id)), 2)

    async def test_minimo_para_iniciar_e_so_host(self):
        table_id = await self.cog.create_table_record(
            self.guild_id, HOST, "campanha", 6)
        await self.cog.join_table(self.guild_id, table_id, PLAYER2)
        with self.assertRaises(RpgError):  # campanha precisa de 3
            await self.cog.start_table(self.guild_id, HOST)
        await self.cog.join_table(self.guild_id, table_id, PLAYER3)
        with self.assertRaises(RpgError):  # só o anfitrião inicia
            await self.cog.start_table(self.guild_id, PLAYER2)
        table, players = await self.cog.start_table(self.guild_id, HOST)
        self.assertEqual(table["status"], "playing")
        self.assertEqual(len(players), 3)
        with self.assertRaises(RpgError):  # não entra depois que começou
            await self.cog.join_table(self.guild_id, table_id, PLAYER4)
        with self.assertRaises(RpgError):  # não sai no meio
            await self.cog.leave_table(self.guild_id, PLAYER2)

    async def test_encerrar_arquiva_e_libera_jogadores(self):
        table_id = await self.cog.create_table_record(
            self.guild_id, HOST, "oneshot", 4)
        await self.cog.join_table(self.guild_id, table_id, PLAYER2)
        with self.assertRaises(RpgError):
            await self.cog.close_table(self.guild_id, PLAYER2)
        table = await self.cog.close_table(self.guild_id, HOST)
        self.assertEqual(table["status"], "closed")
        # Encerrada não bloqueia mesa nova.
        new_id = await self.cog.create_table_record(
            self.guild_id, HOST, "oneshot", 4)
        self.assertNotEqual(new_id, table_id)

    async def test_personagem_e_canal(self):
        table_id = await self.cog.create_table_record(
            self.guild_id, HOST, "oneshot", 4)
        await self.cog.set_channel(table_id, self.channel_id)
        by_channel = await self.cog.get_table_by_channel(self.channel_id)
        self.assertEqual(by_channel["id"], table_id)
        await self.cog.set_character(
            self.guild_id, HOST, "Vera", "investigadora cética")
        players = await self.cog.get_players(table_id)
        self.assertEqual(players[0]["character_name"], "Vera")
        self.assertEqual(players[0]["character_concept"],
                         "investigadora cética")


class TestRpgDados(unittest.TestCase):
    def test_critico_e_desastre_natural(self):
        class FakeRng:
            def __init__(self, value):
                self.value = value

            def randint(self, a, b):
                return self.value

        crit = roll_d20(3, rng=FakeRng(20))
        self.assertEqual((crit["total"], crit["reading"]),
                         (23, "crítico natural"))
        fumble = roll_d20(5, rng=FakeRng(1))
        self.assertEqual((fumble["total"], fumble["reading"]),
                         (6, "desastre natural"))

    def test_faixas_de_leitura(self):
        rng = random.Random(42)
        for _ in range(200):
            result = roll_d20(2, rng=rng)
            self.assertTrue(1 <= result["die"] <= 20)
            self.assertEqual(result["total"], result["die"] + 2)


if __name__ == "__main__":
    unittest.main()


class TestRpgJogar(BotTestCase):
    """Fluxo /rpg jogar: tela única, jogadores selecionados, mesa pronta."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.cog = RpgManager(self.bot)
        await self.cog.create_tables()

    async def test_cria_mesa_pronta_com_selecionados(self):
        table_id = await self.cog.create_table_with_players(
            self.guild_id, HOST, "oneshot", 3,
            [(PLAYER2, False), (PLAYER3, False)])
        table = await self.cog.get_table(table_id)
        self.assertEqual(table["status"], "playing")
        self.assertEqual(table["max_players"], 3)
        players = await self.cog.get_players(table_id)
        self.assertEqual([p["user_id"] for p in players],
                         [HOST, PLAYER2, PLAYER3])

    async def test_validacoes_da_selecao(self):
        casos = [
            # quantidade diferente do total escolhido
            ("oneshot", 4, [(PLAYER2, False)]),
            ("oneshot", 2, [(PLAYER2, False), (PLAYER3, False)]),
            # duplicado
            ("oneshot", 3, [(PLAYER2, False), (PLAYER2, False)]),
            # anfitrião duplicado
            ("oneshot", 2, [(HOST, False)]),
            # bot não joga
            ("oneshot", 2, [(PLAYER2, True)]),
            # campanha abaixo do mínimo de 3
            ("campanha", 2, [(PLAYER2, False)]),
            # total fora da faixa
            ("oneshot", 7, [(PLAYER2, False)]),
        ]
        for version, total, selected in casos:
            with self.assertRaises(RpgError, msg=(version, total, selected)):
                await self.cog.create_table_with_players(
                    self.guild_id, HOST, version, total, selected)
        # Nenhuma tentativa inválida deixou mesa para trás.
        row = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM rpg_tables")
        self.assertEqual(row["total"], 0)

    async def test_selecionado_em_outra_mesa_bloqueia(self):
        await self.cog.create_table_with_players(
            self.guild_id, PLAYER2, "oneshot", 2, [(PLAYER3, False)])
        with self.assertRaises(RpgError):
            await self.cog.create_table_with_players(
                self.guild_id, HOST, "oneshot", 2, [(PLAYER2, False)])
        with self.assertRaises(RpgError):  # anfitrião já em mesa
            await self.cog.create_table_with_players(
                self.guild_id, PLAYER2, "oneshot", 2, [(PLAYER4, False)])

    async def test_canal_privado_so_dos_participantes(self):
        from unittest.mock import AsyncMock, MagicMock

        import discord

        guild = MagicMock()
        guild.categories = []
        guild.default_role = MagicMock(name="everyone")
        guild.me = MagicMock(name="bot")
        category = MagicMock(name="categoria")
        channel = MagicMock(name="canal")
        guild.create_category = AsyncMock(return_value=category)
        guild.create_text_channel = AsyncMock(return_value=channel)
        members = [MagicMock(name=f"m{i}") for i in range(3)]

        created = await self.cog._create_private_channel(
            guild, 7, "oneshot", members)
        self.assertIs(created, channel)
        guild.create_category.assert_awaited_once()
        kwargs = guild.create_text_channel.await_args.kwargs
        self.assertEqual(
            guild.create_text_channel.await_args.args[0], "rpg-mesa-7")
        overwrites = kwargs["overwrites"]
        self.assertFalse(
            overwrites[guild.default_role].view_channel)
        self.assertTrue(overwrites[guild.me].view_channel)
        for member in members:
            self.assertTrue(overwrites[member].view_channel)
            self.assertTrue(overwrites[member].send_messages)
        # Ninguém além de everyone/bot/participantes nas permissões.
        self.assertEqual(len(overwrites), 2 + len(members))
        self.assertIsInstance(
            overwrites[guild.default_role], discord.PermissionOverwrite)

    def test_tela_limite_dinamico_de_jogadores(self):
        from cogs.rpg_manager import PlayTableView

        view = PlayTableView(self.cog, HOST)
        self.assertEqual(view.user_select.max_values, 3)  # total 4
        view.total_players = 6
        view.user_select.max_values = view.total_players - 1
        self.assertEqual(view.user_select.max_values, 5)
        self.assertIn("Vamos jogar", view.summary())


class TestRpgFicha(BotTestCase):
    """Ficha guiada: criação nas duas versões, derivados e rolagem."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.cog = RpgManager(self.bot)
        await self.cog.create_tables()

    async def _mesa(self, version="oneshot"):
        selected = [(PLAYER2, False)] if version == "oneshot" else [
            (PLAYER2, False), (PLAYER3, False)]
        total = 2 if version == "oneshot" else 3
        return await self.cog.create_table_with_players(
            self.guild_id, HOST, version, total, selected)

    async def test_ficha_oneshot_completa_e_derivados(self):
        from cogs.rpg_manager import sheet_modifier

        table_id = await self._mesa("oneshot")
        table, character = await self.cog.create_character(
            self.guild_id, HOST, "Vera", "investigadora cética",
            "Perdeu o irmão num caso sem solução.",
            "investigador", "focado",
            ["investigacao", "percepcao", "furtividade"], [])
        self.assertEqual(table["id"], table_id)
        # Focado no Intelecto (+3), Vigor +2, Presença +1.
        self.assertEqual(character["attributes"]["intelecto"], 3)
        self.assertEqual(character["attributes"]["vigor"], 2)
        # Vida = 10 + 2*Vigor; Sanidade = 10 + 2*Presença + bônus 2.
        self.assertEqual(character["max_hp"], 14)
        self.assertEqual(character["hp"], 14)
        self.assertEqual(character["max_sanity"], 14)
        self.assertIsNone(character["max_mana"])
        self.assertEqual(character["spells"], [])
        # Nome/conceito sincronizados no resumo antigo.
        players = await self.cog.get_players(table_id)
        self.assertEqual(players[0]["character_name"], "Vera")
        # Rolagem pela ficha: treinada soma atributo + treino.
        modifier, account = sheet_modifier(character, "Investigação")
        self.assertEqual(modifier, 5)  # Intelecto +3, treino +2
        self.assertIn("treinada", account)
        modifier, _ = sheet_modifier(character, "ocultismo")
        self.assertEqual(modifier, 3)  # sem treino, só Intelecto
        modifier, _ = sheet_modifier(character, "vigor")
        self.assertEqual(modifier, 2)
        self.assertIsNone(sheet_modifier(character, "sorte"))

    async def test_ficha_campanha_magia_e_sem_magia(self):
        await self._mesa("campanha")
        _, mage = await self.cog.create_character(
            self.guild_id, HOST, "Elio", "mago de biblioteca", "",
            "mago", "equilibrado",
            ["ocultismo", "investigacao", "tecnologia"],
            ["luz_arcana", "chama_menor"])
        # Equilibrado: tudo +1. Vida 12, Mana 6 + 2*Intelecto + 4.
        self.assertEqual(mage["max_hp"], 12)
        self.assertEqual(mage["max_mana"], 12)
        self.assertIsNone(mage["max_sanity"])
        self.assertEqual(len(mage["spells"]), 2)
        _, warrior = await self.cog.create_character(
            self.guild_id, PLAYER2, "Bia", "guerreira do norte", "",
            "guerreiro", "resistente",
            ["atletismo", "percepcao", "furtividade"], [])
        # Resistente: Vigor +3, Força +2; Vida 10 + 6 + bônus 6.
        self.assertEqual(warrior["max_hp"], 22)
        self.assertIsNone(warrior["max_mana"])
        # Ver a ficha de outro participante lê do banco.
        fetched = await self.cog.get_character(
            warrior["table_id"], PLAYER2)
        self.assertEqual(fetched["name"], "Bia")
        self.assertEqual(fetched["attributes"]["vigor"], 3)

    async def test_uma_ficha_por_jogador_e_substituicao(self):
        await self._mesa("oneshot")
        args = (self.guild_id, HOST, "Vera", "investigadora", "",
                "investigador", "equilibrado",
                ["investigacao", "percepcao", "medicina"], [])
        await self.cog.create_character(*args)
        with self.assertRaises(RpgError):  # sem replace, bloqueia
            await self.cog.create_character(*args)
        _, replaced = await self.cog.create_character(
            self.guild_id, HOST, "Vera 2", "ocultista arrependida", "",
            "ocultista", "equilibrado",
            ["ocultismo", "investigacao", "percepcao"], [],
            replace=True)
        self.assertEqual(replaced["name"], "Vera 2")
        row = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM rpg_characters")
        self.assertEqual(row["total"], 1)

    async def test_validacoes_da_ficha(self):
        # Sem mesa ativa.
        with self.assertRaises(RpgError):
            await self.cog.create_character(
                self.guild_id, HOST, "Vera", "x", "", "investigador",
                "equilibrado",
                ["investigacao", "percepcao", "medicina"], [])
        await self._mesa("campanha")
        base = dict(name="Elio", concept="mago", story="",
                    archetype_key="mago", preset="equilibrado",
                    skills=["ocultismo", "investigacao", "tecnologia"],
                    spells=["luz_arcana", "chama_menor"])
        casos = [
            {**base, "archetype_key": "investigador"},  # outra versão
            {**base, "preset": "apelão"},
            {**base, "skills": ["ocultismo", "investigacao"]},
            {**base, "skills": ["ocultismo", "ocultismo", "medicina"]},
            {**base, "skills": ["ocultismo", "investigacao", "sorte"]},
            {**base, "spells": ["luz_arcana"]},  # mago escolhe 2
            {**base, "spells": ["luz_arcana", "bola_de_fogo"]},
            {**base, "name": "  "},
            # guerreiro não usa magia
            {**base, "archetype_key": "guerreiro"},
        ]
        for caso in casos:
            with self.assertRaises(RpgError, msg=caso):
                await self.cog.create_character(
                    self.guild_id, HOST, **caso)
        # Não participante da mesa.
        with self.assertRaises(RpgError):
            await self.cog.create_character(
                self.guild_id, PLAYER4, **base)
        row = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM rpg_characters")
        self.assertEqual(row["total"], 0)

    async def test_mesa_encerrada_nao_aceita_ficha(self):
        await self._mesa("oneshot")
        await self.cog.close_table(self.guild_id, HOST)
        with self.assertRaises(RpgError):
            await self.cog.create_character(
                self.guild_id, HOST, "Vera", "investigadora", "",
                "investigador", "equilibrado",
                ["investigacao", "percepcao", "medicina"], [])

    def test_tela_da_ficha_resumo_e_magias(self):
        from cogs.rpg_manager import CharacterSheetView

        table = {"id": 1, "version": "campanha"}
        view = CharacterSheetView(self.cog, HOST, table)
        self.assertEqual(view.archetype, "mago")
        self.assertFalse(view.spells_select.disabled)
        view.name, view.concept = "Elio", "mago de biblioteca"
        view.skills = ["ocultismo", "investigacao", "tecnologia"]
        view.spells = ["luz_arcana", "cura_leve"]
        summary = view.summary()
        self.assertIn("Elio", summary)
        self.assertIn("Mana", summary)
        view.archetype = "guerreiro"
        view._sync_options()
        self.assertTrue(view.spells_select.disabled)
        self.assertEqual(view.spells, [])


class TestRpgJornada(BotTestCase):
    """Banco da jornada: inventário, slots, livro-razão e progressão."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.cog = RpgManager(self.bot)
        await self.cog.create_tables()
        self.table_id = await self.cog.create_table_with_players(
            self.guild_id, HOST, "oneshot", 2, [(PLAYER2, False)])
        await self.cog.create_character(
            self.guild_id, HOST, "Vera", "investigadora cética", "",
            "investigador", "focado",
            ["investigacao", "percepcao", "furtividade"], [])

    async def test_tabelas_e_migracao_idempotente(self):
        # Rodar de novo não quebra nem apaga o que existe.
        await self.cog.ganhar_item(
            self.guild_id, HOST, "Lanterna", origin="narrador")
        await self.cog.create_tables()
        await self.cog.create_tables()
        items = await self.cog.get_inventory(self.table_id, HOST)
        self.assertEqual([i["name"] for i in items], ["Lanterna"])
        character = await self.cog.get_character(self.table_id, HOST)
        self.assertEqual((character["xp"], character["level"]), (0, 1))
        for table in ("rpg_character_items", "rpg_character_events",
                      "rpg_character_conditions"):
            row = await self.db.fetch_one(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name = ?", (table,))
            self.assertIsNotNone(row, table)

    async def test_ganhar_empilha_usar_e_perder(self):
        await self.cog.ganhar_item(
            self.guild_id, HOST, "Poção de foco", quantity=2,
            origin="quest")
        gained = await self.cog.ganhar_item(
            self.guild_id, HOST, "poção de foco", quantity=1,
            origin="combate")
        self.assertEqual(gained["quantity"], 3)  # empilhou
        used = await self.cog.usar_item(
            self.guild_id, HOST, "Poção de foco")
        self.assertEqual(used["quantity"], 2)
        with self.assertRaises(RpgError):  # mais do que tem
            await self.cog.perder_item(
                self.guild_id, HOST, "Poção de foco", quantity=5)
        with self.assertRaises(RpgError):  # não está na mochila
            await self.cog.usar_item(self.guild_id, HOST, "Espada")
        await self.cog.perder_item(
            self.guild_id, HOST, "Poção de foco", quantity=2)
        self.assertEqual(
            await self.cog.get_inventory(self.table_id, HOST), [])
        types = [e["event_type"] for e in reversed(
            await self.cog.get_journey(self.table_id, HOST))]
        self.assertEqual(types[-4:], ["item_ganho", "item_ganho",
                                      "item_usado", "item_perdido"])

    async def test_equipar_trocar_desequipar_e_slot_invalido(self):
        await self.cog.ganhar_item(
            self.guild_id, HOST, "Revólver antigo",
            slot="arma_principal", effect="+1 de dano", origin="mestre")
        await self.cog.ganhar_item(
            self.guild_id, HOST, "Pistola de prata",
            slot="arma", effect="+2 contra o paranormal",
            origin="quest")
        await self.cog.ganhar_item(
            self.guild_id, HOST, "Amuleto da avó", slot="acessorio",
            effect="+1 de sanidade", origin="narrador")
        await self.cog.ganhar_item(
            self.guild_id, HOST, "Anel de ferro", slot="acessorio",
            origin="narrador")
        await self.cog.ganhar_item(
            self.guild_id, HOST, "Diário queimado", item_type="pista",
            origin="narrador")

        equipped = await self.cog.equipar_item(
            self.guild_id, HOST, "Revólver antigo")
        self.assertEqual(equipped["equipped_slot"], "arma_principal")
        # Trocar devolve o anterior à mochila.
        swapped = await self.cog.equipar_item(
            self.guild_id, HOST, "Pistola de prata")
        self.assertEqual(swapped["replaced"], "Revólver antigo")
        equipment = await self.cog.get_equipment(self.table_id, HOST)
        self.assertEqual(equipment["arma_principal"]["name"],
                         "Pistola de prata")
        backpack = [i["name"] for i in
                    await self.cog.get_inventory(self.table_id, HOST)]
        self.assertIn("Revólver antigo", backpack)
        # Acessórios ocupam os dois slots, um item por slot.
        first = await self.cog.equipar_item(
            self.guild_id, HOST, "Amuleto da avó")
        second = await self.cog.equipar_item(
            self.guild_id, HOST, "Anel de ferro")
        self.assertEqual(first["equipped_slot"], "acessorio_1")
        self.assertEqual(second["equipped_slot"], "acessorio_2")
        # Slot inválido e item não equipável são recusados.
        with self.assertRaises(RpgError):
            await self.cog.equipar_item(
                self.guild_id, HOST, "Diário queimado")
        with self.assertRaises(RpgError):
            await self.cog.equipar_item(
                self.guild_id, HOST, "Revólver antigo", slot="armadura")
        with self.assertRaises(RpgError):
            await self.cog.desequipar_item(self.guild_id, HOST, "bolso")
        with self.assertRaises(RpgError):  # slot vazio
            await self.cog.desequipar_item(
                self.guild_id, HOST, "armadura")
        # Desequipar devolve à mochila e registra tudo.
        removed = await self.cog.desequipar_item(
            self.guild_id, HOST, "arma_principal")
        self.assertEqual(removed["name"], "Pistola de prata")
        equipment = await self.cog.get_equipment(self.table_id, HOST)
        self.assertNotIn("arma_principal", equipment)
        types = [e["event_type"] for e in
                 await self.cog.get_journey(self.table_id, HOST)]
        self.assertIn("item_equipado", types)
        self.assertIn("item_desequipado", types)

    async def test_recursos_respeitam_limites(self):
        character = await self.cog.get_character(self.table_id, HOST)
        max_hp, max_sanity = character["max_hp"], character["max_sanity"]
        hurt = await self.cog.aplicar_dano(
            self.guild_id, HOST, 999, origin="combate")
        self.assertEqual((hurt["new"], hurt["delta"]), (0, -max_hp))
        healed = await self.cog.curar(self.guild_id, HOST, 999)
        self.assertEqual(healed["new"], max_hp)
        sanity = await self.cog.perder_sanidade(
            self.guild_id, HOST, 3, description="Viu o símbolo errado.")
        self.assertEqual(sanity["new"], max_sanity - 3)
        back = await self.cog.recuperar_sanidade(
            self.guild_id, HOST, 999)
        self.assertEqual(back["new"], max_sanity)
        # One-shot não tem mana.
        with self.assertRaises(RpgError):
            await self.cog.gastar_mana(self.guild_id, HOST, 1)
        with self.assertRaises(RpgError):  # quantidade inválida
            await self.cog.aplicar_dano(self.guild_id, HOST, 0)

    async def test_xp_sobe_nivel_e_registra(self):
        result = await self.cog.ganhar_xp(
            self.guild_id, HOST, 90, origin="quest")
        self.assertEqual((result["level"], result["level_up"]), (1, False))
        result = await self.cog.ganhar_xp(
            self.guild_id, HOST, 250, origin="sessao",
            description="Sobreviveu ao primeiro caso.")
        # 340 XP: nível 3 (limiares 100 e 300).
        self.assertEqual((result["xp"], result["level"]), (340, 3))
        self.assertTrue(result["level_up"])
        character = await self.cog.get_character(self.table_id, HOST)
        self.assertEqual((character["xp"], character["level"]), (340, 3))
        events = await self.cog.get_journey(self.table_id, HOST)
        self.assertEqual(events[0]["event_type"], "nivel")
        self.assertEqual(events[1]["event_type"], "xp")

    async def test_pista_condicao_e_jornada_em_ordem(self):
        await self.cog.registrar_pista(
            self.guild_id, HOST, "O símbolo se repete no porão.")
        await self.cog.aplicar_condicao(
            self.guild_id, HOST, "Abalada", duration="até descansar",
            origin="narrador")
        conditions = await self.cog.get_conditions(self.table_id, HOST)
        self.assertEqual([c["name"] for c in conditions], ["Abalada"])
        await self.cog.remover_condicao(self.guild_id, HOST, "abalada")
        self.assertEqual(
            await self.cog.get_conditions(self.table_id, HOST), [])
        with self.assertRaises(RpgError):  # já removida
            await self.cog.remover_condicao(self.guild_id, HOST, "Abalada")
        await self.cog.registrar_conquista(
            self.guild_id, HOST, "Primeiro caso encerrado.")
        journey = await self.cog.get_journey(self.table_id, HOST)
        # Mais recentes primeiro; ficha criada é o registro mais antigo.
        self.assertEqual(journey[0]["event_type"], "conquista")
        self.assertEqual(journey[-1]["event_type"], "ficha")
        types = [e["event_type"] for e in journey]
        self.assertIn("pista", types)
        self.assertEqual(types.count("condicao"), 2)

    async def test_validacoes_participante_e_sem_ficha(self):
        # PLAYER2 está na mesa mas não tem ficha.
        with self.assertRaises(RpgError):
            await self.cog.ganhar_item(self.guild_id, PLAYER2, "Chave")
        # PLAYER4 nem está na mesa.
        with self.assertRaises(RpgError):
            await self.cog.ganhar_xp(self.guild_id, PLAYER4, 10)
        with self.assertRaises(RpgError):  # origem inválida
            await self.cog.ganhar_item(
                self.guild_id, HOST, "Chave", origin="trapaça")
        with self.assertRaises(RpgError):  # tipo inválido
            await self.cog.ganhar_item(
                self.guild_id, HOST, "Chave", item_type="lendário")
        with self.assertRaises(RpgError):  # slot inválido ao ganhar
            await self.cog.ganhar_item(
                self.guild_id, HOST, "Chave", slot="bolso")

    async def test_mana_na_campanha(self):
        await self.cog.close_table(self.guild_id, HOST)
        await self.cog.create_table_with_players(
            self.guild_id, HOST, "campanha", 3,
            [(PLAYER2, False), (PLAYER3, False)])
        await self.cog.create_character(
            self.guild_id, HOST, "Elio", "mago de biblioteca", "",
            "mago", "equilibrado",
            ["ocultismo", "investigacao", "tecnologia"],
            ["luz_arcana", "chama_menor"])
        spent = await self.cog.gastar_mana(self.guild_id, HOST, 999)
        self.assertEqual(spent["new"], 0)
        recovered = await self.cog.recuperar_mana(
            self.guild_id, HOST, 4)
        self.assertEqual(recovered["new"], 4)
        with self.assertRaises(RpgError):  # campanha não tem sanidade
            await self.cog.perder_sanidade(self.guild_id, HOST, 1)


class TestRpgConta(BotTestCase):
    """Conta do jogador: raça na ficha, lista própria e detalhe."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.cog = RpgManager(self.bot)
        await self.cog.create_tables()

    async def _ficha_oneshot(self, user=HOST, name="Vera",
                             race="marcado"):
        await self.cog.create_table_with_players(
            self.guild_id, HOST, "oneshot", 2, [(PLAYER2, False)])
        table, character = await self.cog.create_character(
            self.guild_id, user, name, "investigadora cética", "",
            "investigador", "focado",
            ["investigacao", "percepcao", "furtividade"], [],
            race=race)
        return table, character

    async def test_raca_nas_duas_versoes_e_validacao(self):
        _, character = await self._ficha_oneshot()
        self.assertEqual(character["race"], "marcado")
        await self.cog.close_table(self.guild_id, HOST)
        await self.cog.create_table_with_players(
            self.guild_id, HOST, "campanha", 3,
            [(PLAYER2, False), (PLAYER3, False)])
        _, mage = await self.cog.create_character(
            self.guild_id, HOST, "Elio", "mago de biblioteca", "",
            "mago", "equilibrado",
            ["ocultismo", "investigacao", "tecnologia"],
            ["luz_arcana", "chama_menor"], race="elfo")
        self.assertEqual(mage["race"], "elfo")
        # Raça de outra versão não entra; padrão é Humano.
        with self.assertRaises(RpgError):
            await self.cog.create_character(
                self.guild_id, PLAYER2, "Bia", "guerreira", "",
                "guerreiro", "resistente",
                ["atletismo", "percepcao", "furtividade"], [],
                race="marcado")
        _, warrior = await self.cog.create_character(
            self.guild_id, PLAYER2, "Bia", "guerreira", "",
            "guerreiro", "resistente",
            ["atletismo", "percepcao", "furtividade"], [])
        self.assertEqual(warrior["race"], "humano")
        # Tela da ficha mostra a raça e os botões de atributos.
        from cogs.rpg_manager import CharacterSheetView
        view = CharacterSheetView(
            self.cog, HOST, {"id": 9, "version": "campanha"})
        self.assertEqual(view.race, "humano")
        self.assertIn("elfo", [o.value for o in view.race_select.options])
        self.assertIn("Raça", view.summary())

    async def test_migracao_raca_padrao_humano(self):
        # Banco antigo: ficha sem a coluna race.
        await self.db.execute("DROP TABLE rpg_characters")
        await self.db.execute("""
            CREATE TABLE rpg_characters (
                table_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                name TEXT NOT NULL, concept TEXT NOT NULL, story TEXT,
                archetype TEXT NOT NULL, attributes TEXT NOT NULL,
                skills TEXT NOT NULL, hp INTEGER NOT NULL,
                max_hp INTEGER NOT NULL, sanity INTEGER,
                max_sanity INTEGER, mana INTEGER, max_mana INTEGER,
                spells TEXT NOT NULL DEFAULT '[]',
                xp INTEGER NOT NULL DEFAULT 0,
                level INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                PRIMARY KEY (table_id, user_id))""")
        table_id = await self.cog.create_table_with_players(
            self.guild_id, HOST, "oneshot", 2, [(PLAYER2, False)])
        await self.db.execute("""
            INSERT INTO rpg_characters VALUES
            (?, ?, 'Antiga', 'ficha velha', NULL, 'investigador',
             '{"forca":0,"agilidade":0,"intelecto":3,"presenca":1,
               "vigor":2}',
             '["investigacao"]', 14, 14, 14, 14, NULL, NULL, '[]',
             0, 1, '2026-12-17')""", (table_id, HOST))
        await self.cog.create_tables()  # migração idempotente
        await self.cog.create_tables()
        character = await self.cog.get_character(table_id, HOST)
        self.assertEqual(character["race"], "humano")

    async def test_conta_lista_so_as_proprias_fichas(self):
        table1, _ = await self._ficha_oneshot()
        # Outro jogador também tem ficha na mesma mesa.
        await self.cog.create_character(
            self.guild_id, PLAYER2, "Rui", "jornalista curioso", "",
            "jornalista", "equilibrado",
            ["persuasao", "percepcao", "investigacao"], [])
        await self.cog.close_table(self.guild_id, HOST)
        # Segunda ficha do HOST, em mesa arquivada depois.
        table2 = await self.cog.create_table_with_players(
            self.guild_id, HOST, "campanha", 3,
            [(PLAYER2, False), (PLAYER3, False)])
        await self.cog.create_character(
            self.guild_id, HOST, "Elio", "mago de biblioteca", "",
            "mago", "equilibrado",
            ["ocultismo", "investigacao", "tecnologia"],
            ["luz_arcana", "chama_menor"], race="elfo")
        await self.cog.ganhar_xp(self.guild_id, HOST, 150)
        # Conta do servidor: XP/patente, fragmentos e guilda.
        await self.db.execute(
            "INSERT INTO member_xp VALUES (?, ?, 1116, 6)",
            (self.guild_id, HOST))
        await self.db.execute(
            "INSERT INTO fragment_wallets VALUES (?, ?, 115)",
            (self.guild_id, HOST))
        await self.db.execute("""
            INSERT INTO guilds (server_id, name, tag, leader_id)
            VALUES (?, 'Equipe Caos', 'CAOS', ?)""",
            (self.guild_id, HOST))
        guild_id = (await self.db.fetch_one(
            "SELECT id FROM guilds"))["id"]
        await self.db.execute(
            "INSERT INTO guild_members "
            "(guild_id, server_id, user_id, role) VALUES (?, ?, ?, 'leader')",
            (guild_id, self.guild_id, HOST))

        account = await self.cog.get_account(self.guild_id, HOST)
        self.assertEqual(account["xp"], 1116)
        self.assertEqual(account["level"], 6)
        self.assertEqual(account["rank"], "Mortal")
        self.assertEqual(account["fragments"], 115)
        self.assertEqual(account["guild"]["name"], "Equipe Caos")
        names = [e["character"]["name"] for e in account["characters"]]
        self.assertEqual(sorted(names), ["Elio", "Vera"])  # sem o Rui
        by_name = {e["character"]["name"]: e
                   for e in account["characters"]}
        self.assertEqual(by_name["Vera"]["character"]["race"], "marcado")
        self.assertEqual(by_name["Vera"]["table"]["status"], "closed")
        self.assertEqual(by_name["Elio"]["character"]["race"], "elfo")
        self.assertEqual(by_name["Elio"]["character"]["level"], 2)
        embed = self.cog._account_embed(account)
        text = embed.title + " ".join(
            f"{f.name} {f.value}" for f in embed.fields)
        self.assertIn("Vera", text)
        self.assertIn("Marcado pelo Paranormal", text)
        self.assertNotIn("Rui", text)

        # Detalhe abre o personagem certo, com jornada e inventário.
        detail = await self.cog.get_account_character(
            self.guild_id, HOST, table2)
        self.assertEqual(detail["character"]["name"], "Elio")
        self.assertTrue(detail["journey"])
        detail_embed = self.cog._account_detail_embed(detail)
        detail_text = detail_embed.title + " ".join(
            f"{f.name} {f.value}" for f in detail_embed.fields)
        self.assertIn("Elfo", detail_text)
        self.assertIn("jornada", detail_text.lower())
        # Personagem de outro jogador não abre pela conta.
        self.assertIsNone(await self.cog.get_account_character(
            self.guild_id, PLAYER2, table2))
        self.assertIsNone(await self.cog.get_account_character(
            self.guild_id, HOST, 999999))

    async def test_conta_sem_fichas(self):
        account = await self.cog.get_account(self.guild_id, PLAYER4)
        self.assertEqual(account["characters"], [])
        self.assertEqual((account["xp"], account["level"],
                          account["fragments"]), (0, 1, 0))
        self.assertIsNone(account["guild"])
        embed = self.cog._account_embed(account)
        text = " ".join(f.value for f in embed.fields)
        self.assertIn("/rpg jogar", text)
        self.assertIn("/rpg ficha criar", text)
