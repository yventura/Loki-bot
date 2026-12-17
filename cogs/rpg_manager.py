"""RPG em grupo com o Loki como mestre (protótipo).

Estrutura jogável: menu de criação de mesa, canal de texto privado
só dos participantes, lobby com vagas, ficha mínima e rolagem de
dado auditável. A narração por IA entra na etapa seguinte; aqui o
motor (estado, regras, dados) já nasce separado da narração, como
no conceito aprovado pelo Yuri.
"""

import json
import logging
import random
import unicodedata
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands

from cogs.community_manager import calculate_level, get_rank_name

logger = logging.getLogger(__name__)

VERSIONS = {
    "oneshot": {
        "label": "One-shot paranormal",
        "emoji": "🕯️",
        "min_players": 2,
        "description": "História fechada de uma sessão: investigação e horror.",
    },
    "campanha": {
        "label": "Campanha com magia",
        "emoji": "🔮",
        "min_players": 3,
        "description": "Temporada extensa de fantasia, com magia e mundo persistente.",
    },
}

STATUS_LABELS = {
    "lobby": "aguardando jogadores",
    "playing": "em andamento",
    "closed": "encerrada",
}

# ---------- sistema de ficha (original, motor determinístico) ----------
# Atributos são modificadores (-1 a +3), não valores de planilha:
# o dado é 1d20 + atributo (+2 se a perícia for treinada).

ATTRIBUTES = {
    "forca": "Força",
    "agilidade": "Agilidade",
    "intelecto": "Intelecto",
    "presenca": "Presença",
    "vigor": "Vigor",
}

SKILLS = {
    "investigacao": ("Investigação", "intelecto"),
    "ocultismo": ("Ocultismo", "intelecto"),
    "medicina": ("Medicina", "intelecto"),
    "furtividade": ("Furtividade", "agilidade"),
    "persuasao": ("Persuasão", "presenca"),
    "atletismo": ("Atletismo", "forca"),
    "percepcao": ("Percepção", "presenca"),
    "tecnologia": ("Tecnologia", "intelecto"),
}

TRAINED_BONUS = 2

# Arquétipos por versão: atributo principal, bônus de Vida,
# bônus do recurso da versão (Sanidade no one-shot, Mana na
# campanha) e se usa magia.
ARCHETYPES = {
    "oneshot": {
        "investigador": {
            "label": "Investigador", "primary": "intelecto",
            "hp_bonus": 0, "resource_bonus": 2, "magic": False,
            "description": "Segue pistas que ninguém mais vê."},
        "ocultista": {
            "label": "Ocultista", "primary": "intelecto",
            "hp_bonus": 0, "resource_bonus": 4, "magic": False,
            "description": "Estudou o que não devia; sabe os nomes certos."},
        "medico": {
            "label": "Médico", "primary": "intelecto",
            "hp_bonus": 2, "resource_bonus": 2, "magic": False,
            "description": "Mantém a equipe viva e de pé."},
        "jornalista": {
            "label": "Jornalista", "primary": "presenca",
            "hp_bonus": 0, "resource_bonus": 2, "magic": False,
            "description": "Abre portas e bocas com as perguntas certas."},
        "ex_policial": {
            "label": "Ex-policial", "primary": "agilidade",
            "hp_bonus": 4, "resource_bonus": 0, "magic": False,
            "description": "Treino, sangue-frio e mão firme."},
        "sensitivo": {
            "label": "Sensitivo", "primary": "presenca",
            "hp_bonus": 0, "resource_bonus": 0, "magic": False,
            "description": "Sente o outro lado — e ele sente de volta."},
    },
    "campanha": {
        "mago": {
            "label": "Mago", "primary": "intelecto",
            "hp_bonus": 0, "resource_bonus": 4, "magic": True,
            "description": "Estudo e vontade moldando o mundo."},
        "clerigo": {
            "label": "Clérigo", "primary": "presenca",
            "hp_bonus": 2, "resource_bonus": 2, "magic": True,
            "description": "Fé que cura, protege e repele o escuro."},
        "druida": {
            "label": "Druida", "primary": "presenca",
            "hp_bonus": 2, "resource_bonus": 2, "magic": True,
            "description": "A natureza responde a quem sabe escutar."},
        "guerreiro": {
            "label": "Guerreiro", "primary": "forca",
            "hp_bonus": 6, "resource_bonus": 0, "magic": False,
            "description": "A linha de frente, simples assim."},
        "ladino": {
            "label": "Ladino", "primary": "agilidade",
            "hp_bonus": 2, "resource_bonus": 0, "magic": False,
            "description": "Sombras, fechaduras e saídas rápidas."},
        "bardo": {
            "label": "Bardo", "primary": "presenca",
            "hp_bonus": 0, "resource_bonus": 2, "magic": True,
            "description": "História e música virando magia."},
    },
}

# Raças por versão: identidade e registro do personagem.
# Neste protótipo raça NÃO dá bônus mecânico — quem manda nos
# números é arquétipo/classe + atributos. Se um dia der bônus,
# entra aqui, pequeno e documentado na ficha.
RACES = {
    "oneshot": {
        "humano": {
            "label": "Humano",
            "description": "Sem marca nenhuma. Por enquanto."},
        "marcado": {
            "label": "Marcado pelo Paranormal",
            "description": "Algo do outro lado deixou uma assinatura."},
        "hibrido": {
            "label": "Híbrido",
            "description": "Nem totalmente deste lado, nem do outro."},
        "descendente": {
            "label": "Descendente de Ocultistas",
            "description": "A família mexia com isso há gerações."},
    },
    "campanha": {
        "humano": {
            "label": "Humano",
            "description": "Adaptável e teimoso, como sempre."},
        "elfo": {
            "label": "Elfo",
            "description": "Longevo, preciso e um pouco distante."},
        "anao": {
            "label": "Anão",
            "description": "Pedra, forja e palavra dada."},
        "halfling": {
            "label": "Halfling",
            "description": "Pequeno, ágil e difícil de abalar."},
        "orc": {
            "label": "Orc",
            "description": "Força bruta e honra de clã."},
        "gnomo": {
            "label": "Gnomo",
            "description": "Curioso, inventivo e inquieto."},
    },
}

DEFAULT_RACE = "humano"


def race_label(version: str, race_key) -> str:
    """Nome exibível da raça; chave antiga/desconhecida vira Humano."""
    races = RACES.get(version, {})
    info = races.get(race_key) or races.get(DEFAULT_RACE)
    return info["label"] if info else "Humano"


# Magias iniciais originais da campanha (escolher 2 quem usa magia).
SPELLS = {
    "luz_arcana": ("Luz Arcana", "Uma esfera de luz que acompanha você."),
    "escudo_etereo": ("Escudo Etéreo", "Barreira breve contra um golpe."),
    "chama_menor": ("Chama Menor", "Fogo pequeno, preciso e teimoso."),
    "cura_leve": ("Cura Leve", "Fecha ferimentos leves de um aliado."),
    "vinculo_selvagem": ("Vínculo Selvagem",
                         "Entende e acalma uma fera próxima."),
    "ilusao_breve": ("Ilusão Breve", "Som ou imagem falsa por instantes."),
    "passo_silencioso": ("Passo Silencioso",
                         "Seus passos não fazem barulho por um tempo."),
    "rajada_de_vento": ("Rajada de Vento",
                        "Empurra criaturas e objetos leves."),
}

ATTRIBUTE_PRESETS = {
    "equilibrado": {
        "label": "Equilibrado",
        "description": "Um pouco de tudo: todos os atributos em +1."},
    "focado": {
        "label": "Focado",
        "description": "Brilha no atributo principal do arquétipo (+3)."},
    "resistente": {
        "label": "Resistente",
        "description": "Muita Vida: Vigor +3 e Força +2."},
}


def build_attributes(preset: str, primary: str) -> dict:
    """Distribuição de atributos por preset, sem planilha."""
    if preset == "equilibrado":
        return {key: 1 for key in ATTRIBUTES}
    if preset == "focado":
        attributes = {key: 0 for key in ATTRIBUTES}
        attributes[primary] = 3
        support = "vigor" if primary != "vigor" else "forca"
        attributes[support] = 2
        attributes["presenca"] = max(attributes["presenca"], 1)
        return attributes
    if preset == "resistente":
        attributes = {"forca": 2, "agilidade": 1, "intelecto": 0,
                      "presenca": 1, "vigor": 3}
        attributes[primary] = max(attributes[primary], 2)
        return attributes
    raise RpgError("Distribuição de atributos inválida.")


def derived_resources(version: str, archetype_key: str,
                      attributes: dict) -> dict:
    """Vida/Sanidade/Mana máximas, determinísticas a partir da ficha."""
    archetype = ARCHETYPES[version][archetype_key]
    max_hp = 10 + 2 * attributes["vigor"] + archetype["hp_bonus"]
    if version == "oneshot":
        max_sanity = (10 + 2 * attributes["presenca"]
                      + archetype["resource_bonus"])
        return {"max_hp": max_hp, "max_sanity": max_sanity,
                "max_mana": None}
    max_mana = None
    if archetype["magic"]:
        max_mana = (6 + 2 * attributes[archetype["primary"]]
                    + archetype["resource_bonus"])
    return {"max_hp": max_hp, "max_sanity": None, "max_mana": max_mana}


def _normalize(text: str) -> str:
    """Minúsculas sem acento, para casar perícia/atributo digitado."""
    decomposed = unicodedata.normalize("NFKD", text.strip().lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def sheet_modifier(character: dict, term: str):
    """Modificador da ficha para um atributo/perícia, ou None.

    Retorna (modificador, explicação da conta). Perícia treinada
    soma o atributo ligado + bônus de treino; perícia não treinada
    usa só o atributo; atributo usa o próprio valor.
    """
    if not character:
        return None
    key = _normalize(term).replace(" ", "_")
    attributes = character["attributes"]
    if key in ATTRIBUTES:
        value = attributes[key]
        return value, f"{ATTRIBUTES[key]} {value:+d}"
    if key in SKILLS:
        label, attribute = SKILLS[key]
        value = attributes[attribute]
        if key in character["skills"]:
            total = value + TRAINED_BONUS
            return total, (f"{label} treinada: {ATTRIBUTES[attribute]} "
                           f"{value:+d} + treino {TRAINED_BONUS:+d}")
        return value, f"{label} sem treino: {ATTRIBUTES[attribute]} {value:+d}"
    return None


class RpgError(Exception):
    """Erro de regra da mesa, com mensagem pronta para o jogador."""


def roll_d20(modifier: int, rng=None) -> dict:
    """Rola 1d20 + modificador e lê o resultado."""
    rng = rng or random
    die = rng.randint(1, 20)
    total = die + modifier
    if die == 20:
        reading = "crítico natural"
    elif die == 1:
        reading = "desastre natural"
    elif total >= 20:
        reading = "sucesso forte"
    elif total >= 15:
        reading = "sucesso"
    elif total >= 10:
        reading = "sucesso parcial"
    else:
        reading = "falha"
    return {"die": die, "modifier": modifier, "total": total, "reading": reading}


# ---------- jornada: inventário, livro-razão, condições, progressão ----------
# Tudo que o personagem ganha durante a história fica no mesmo
# SQLite: itens empilháveis, condições ativas e um livro-razão
# append-only (nada é apagado; correção é um novo registro). O
# narrador IA futuro só chama as funções do motor — quem valida,
# limita e registra é o código.

ITEM_TYPES = {
    "comum": "Comum",
    "magico": "Mágico",
    "pista": "Pista",
    "documento": "Documento",
}

# Slots de equipamento: um item por slot; o resto vive na mochila.
# Item equipável declara em qual slot entra (acessório serve nos dois).
EQUIPMENT_SLOTS = {
    "arma_principal": "🗡️ Arma principal",
    "arma_secundaria": "🛡️ Arma secundária / escudo",
    "armadura": "🥋 Armadura / roupa",
    "acessorio_1": "💍 Acessório 1",
    "acessorio_2": "💍 Acessório 2",
}

SLOT_ALIASES = {
    "arma": "arma_principal",
    "principal": "arma_principal",
    "secundaria": "arma_secundaria",
    "escudo": "arma_secundaria",
    "roupa": "armadura",
    "acessorio": "acessorio",  # genérico: entra no 1 ou no 2
    "acessorio1": "acessorio_1",
    "acessorio2": "acessorio_2",
}


def normalize_slot(slot):
    """Slot digitado/declarado -> chave canônica, ou None se inválido."""
    if not slot:
        return None
    key = _normalize(slot).replace(" ", "_").replace("-", "_")
    key = SLOT_ALIASES.get(key, key)
    if key in EQUIPMENT_SLOTS or key == "acessorio":
        return key
    return None


EVENT_TYPES = {
    "item_ganho", "item_perdido", "item_usado",
    "item_equipado", "item_desequipado", "xp", "nivel",
    "dano", "cura", "sanidade", "mana", "pista", "conquista",
    "fragmentos", "condicao", "ficha",
}

EVENT_ORIGINS = {
    "quest", "combate", "narrador", "mestre", "sessao", "sistema",
}

EVENT_LABELS = {
    "item_ganho": "🎒 Item ganho",
    "item_perdido": "🎒 Item perdido",
    "item_usado": "🎒 Item usado",
    "item_equipado": "⚔️ Equipou",
    "item_desequipado": "⚔️ Desequipou",
    "xp": "⭐ XP",
    "nivel": "⬆️ Nível",
    "dano": "💥 Dano",
    "cura": "💚 Cura",
    "sanidade": "🧠 Sanidade",
    "mana": "🔮 Mana",
    "pista": "🔎 Pista",
    "conquista": "🏆 Conquista",
    "fragmentos": "💠 Fragmentos",
    "condicao": "🌀 Condição",
    "ficha": "🎭 Ficha",
}


def xp_needed_for_level(level: int) -> int:
    """XP total acumulado para alcançar ``level`` (nível 1 = 0).

    Subir custa 100 × nível atual: nível 2 aos 100 XP, 3 aos 300,
    4 aos 600, 5 aos 1000, e assim por diante. Progressão do
    personagem de RPG, separada do XP do servidor.
    """
    return 50 * level * (level - 1)


def level_from_xp(xp: int) -> int:
    level = 1
    while xp >= xp_needed_for_level(level + 1):
        level += 1
    return level


def xp_progress(xp: int):
    """(nível, XP dentro do nível, XP para o próximo nível)."""
    level = level_from_xp(xp)
    current = xp - xp_needed_for_level(level)
    needed = xp_needed_for_level(level + 1) - xp_needed_for_level(level)
    return level, current, needed


class CreateTableView(discord.ui.View):
    """Menu de criação: versão + vagas, confirmação do anfitrião."""

    def __init__(self, cog: "RpgManager", host_id: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.host_id = host_id
        self.version = "oneshot"
        self.max_players = 4

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.host_id:
            await interaction.response.send_message(
                "Só quem abriu o menu pode configurar esta mesa.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.select(
        placeholder="Escolha a versão do jogo",
        options=[
            discord.SelectOption(
                label=info["label"],
                value=key,
                emoji=info["emoji"],
                description=info["description"],
                default=(key == "oneshot"),
            )
            for key, info in VERSIONS.items()
        ],
        row=0,
    )
    async def version_select(self, interaction, select):
        self.version = select.values[0]
        await interaction.response.defer()

    @discord.ui.select(
        placeholder="Quantos jogadores no máximo? (2 a 6)",
        options=[
            discord.SelectOption(label=f"{n} jogadores", value=str(n),
                                 default=(n == 4))
            for n in range(2, 7)
        ],
        row=1,
    )
    async def players_select(self, interaction, select):
        self.max_players = int(select.values[0])
        await interaction.response.defer()

    @discord.ui.button(label="Criar mesa", style=discord.ButtonStyle.success,
                       emoji="🎲", row=2)
    async def confirm(self, interaction, button):
        await self.cog.confirm_create(interaction, self.version,
                                      self.max_players)
        self.stop()


class PlayTableView(discord.ui.View):
    """Tela única do /rpg jogar, em etapas na mesma mensagem.

    1) versão, 2) quantos vão participar no total (com o anfitrião),
    3) seleção dos demais jogadores, 4) confirmar e a mesa já nasce
    pronta, em andamento, no canal privado.
    """

    def __init__(self, cog: "RpgManager", host_id: int):
        super().__init__(timeout=300)
        self.cog = cog
        self.host_id = host_id
        self.version = "oneshot"
        self.total_players = 4
        self.selected = []

        self.version_select = discord.ui.Select(
            placeholder="1) Qual RPG vocês vão jogar?",
            options=[
                discord.SelectOption(
                    label=info["label"], value=key, emoji=info["emoji"],
                    description=info["description"],
                    default=(key == self.version))
                for key, info in VERSIONS.items()
            ],
            row=0)
        self.version_select.callback = self._on_version

        self.total_select = discord.ui.Select(
            placeholder="2) Quantos vão participar no total?",
            options=[
                discord.SelectOption(
                    label=f"{n} jogadores no total (você + {n - 1})",
                    value=str(n), default=(n == self.total_players))
                for n in range(2, 7)
            ],
            row=1)
        self.total_select.callback = self._on_total

        self.user_select = discord.ui.UserSelect(
            placeholder="3) Selecione os outros jogadores",
            min_values=1,
            max_values=self.total_players - 1,
            row=2)
        self.user_select.callback = self._on_users

        self.confirm_button = discord.ui.Button(
            label="Confirmar e começar", style=discord.ButtonStyle.success,
            emoji="🎲", row=3)
        self.confirm_button.callback = self._on_confirm

        for item in (self.version_select, self.total_select,
                     self.user_select, self.confirm_button):
            self.add_item(item)

    def summary(self) -> str:
        info = VERSIONS[self.version]
        chosen = (", ".join(member.mention for member in self.selected)
                  if self.selected else "ninguém ainda")
        return (
            f"🎲 **Vamos jogar!** Monte a mesa:\n"
            f"• RPG: {info['emoji']} **{info['label']}** "
            f"(mínimo {info['min_players']} jogadores)\n"
            f"• Participantes: **{self.total_players} no total** "
            f"(você + {self.total_players - 1})\n"
            f"• Selecionados: {chosen}\n\n"
            f"Ao confirmar, eu crio o canal privado só de vocês e a "
            f"história já começa.")

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.host_id:
            await interaction.response.send_message(
                "Só quem abriu a tela pode montar esta mesa.",
                ephemeral=True)
            return False
        return True

    async def _refresh(self, interaction):
        for option in self.version_select.options:
            option.default = option.value == self.version
        for option in self.total_select.options:
            option.default = int(option.value) == self.total_players
        self.user_select.max_values = self.total_players - 1
        await interaction.response.edit_message(
            content=self.summary(), view=self)

    async def _on_version(self, interaction):
        self.version = self.version_select.values[0]
        await self._refresh(interaction)

    async def _on_total(self, interaction):
        self.total_players = int(self.total_select.values[0])
        # Se encolheu a mesa, corta o excesso da seleção.
        self.selected = self.selected[:self.total_players - 1]
        await self._refresh(interaction)

    async def _on_users(self, interaction):
        self.selected = list(self.user_select.values)
        await self._refresh(interaction)

    async def _on_confirm(self, interaction):
        await self.cog.confirm_play(
            interaction, self.version, self.total_players, self.selected)
        self.stop()


class LobbyView(discord.ui.View):
    """Botão público de entrada no lobby da mesa."""

    def __init__(self, cog: "RpgManager", table_id: int):
        super().__init__(timeout=3600)
        self.cog = cog
        self.table_id = table_id

    @discord.ui.button(label="Entrar na mesa", style=discord.ButtonStyle.primary,
                       emoji="🚪")
    async def join_button(self, interaction, button):
        await self.cog.join_from_interaction(interaction, self.table_id)


class CharacterIdentityModal(discord.ui.Modal,
                             title="Quem é o seu personagem?"):
    """Etapa 1 da ficha: nome, conceito e história/medo/vínculo."""

    def __init__(self, view: "CharacterSheetView"):
        super().__init__()
        self.view = view
        self.name_input = discord.ui.TextInput(
            label="Nome do personagem", max_length=40,
            default=view.name or None)
        self.concept_input = discord.ui.TextInput(
            label="Conceito em poucas palavras", max_length=120,
            default=view.concept or None)
        self.story_input = discord.ui.TextInput(
            label="História, medo ou vínculo (uma frase)",
            style=discord.TextStyle.paragraph, max_length=300,
            required=False, default=view.story or None)
        for item in (self.name_input, self.concept_input, self.story_input):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        self.view.name = str(self.name_input.value).strip()
        self.view.concept = str(self.concept_input.value).strip()
        self.view.story = str(self.story_input.value).strip()
        await self.view.refresh(interaction)


class CharacterSheetView(discord.ui.View):
    """Criação guiada de ficha, em etapas na mesma mensagem efêmera."""

    def __init__(self, cog: "RpgManager", user_id: int, table,
                 existing=None):
        super().__init__(timeout=600)
        self.cog = cog
        self.user_id = user_id
        self.table = table
        self.version = table["version"]
        self.existing = existing
        self.name = existing["name"] if existing else ""
        self.concept = existing["concept"] if existing else ""
        self.story = existing["story"] if existing else ""
        archetypes = ARCHETYPES[self.version]
        self.archetype = (existing["archetype"] if existing
                          else next(iter(archetypes)))
        self.preset = "equilibrado"
        self.race = (existing.get("race") if existing else None) \
            or DEFAULT_RACE
        if self.race not in RACES[self.version]:
            self.race = DEFAULT_RACE
        self.skills = list(existing["skills"]) if existing else []
        self.spells = list(existing["spells"]) if existing else []

        self.identity_button = discord.ui.Button(
            label="1) Identidade",
            style=discord.ButtonStyle.primary, emoji="🎭", row=0)
        self.identity_button.callback = self._on_identity
        self.confirm_button = discord.ui.Button(
            label=("Substituir ficha" if existing else "Confirmar ficha"),
            style=discord.ButtonStyle.success, emoji="✅", row=0)
        self.confirm_button.callback = self._on_confirm

        self.preset_buttons = {}
        for key, info in ATTRIBUTE_PRESETS.items():
            button = discord.ui.Button(
                label=info["label"], row=0)
            button.callback = self._make_preset_callback(key)
            self.preset_buttons[key] = button
        self.race_select = discord.ui.Select(
            placeholder="2) Raça", row=1)
        self.race_select.callback = self._on_race
        self.archetype_select = discord.ui.Select(
            placeholder="3) Arquétipo/classe", row=2)
        self.archetype_select.callback = self._on_archetype
        self.skills_select = discord.ui.Select(
            placeholder="5) Escolha 3 perícias treinadas",
            min_values=3, max_values=3, row=3)
        self.skills_select.callback = self._on_skills
        self.spells_select = discord.ui.Select(
            placeholder="6) Escolha 2 magias iniciais",
            min_values=2, max_values=2, row=4)
        self.spells_select.callback = self._on_spells

        for item in (self.identity_button,
                     *self.preset_buttons.values(),
                     self.confirm_button,
                     self.race_select, self.archetype_select,
                     self.skills_select, self.spells_select):
            self.add_item(item)
        self._sync_options()

    @property
    def _is_magic(self) -> bool:
        return ARCHETYPES[self.version][self.archetype]["magic"]

    def _sync_options(self):
        self.archetype_select.options = [
            discord.SelectOption(
                label=info["label"], value=key,
                description=info["description"][:100],
                default=(key == self.archetype))
            for key, info in ARCHETYPES[self.version].items()]
        for key, button in self.preset_buttons.items():
            button.style = (
                discord.ButtonStyle.primary if key == self.preset
                else discord.ButtonStyle.secondary)
        self.race_select.options = [
            discord.SelectOption(
                label=info["label"], value=key,
                description=info["description"][:100],
                default=(key == self.race))
            for key, info in RACES[self.version].items()]
        self.skills_select.options = [
            discord.SelectOption(
                label=f"{label} ({ATTRIBUTES[attribute]})", value=key,
                default=(key in self.skills))
            for key, (label, attribute) in SKILLS.items()]
        self.spells_select.options = [
            discord.SelectOption(
                label=label, value=key, description=description[:100],
                default=(key in self.spells))
            for key, (label, description) in SPELLS.items()]
        # Magias só para quem usa magia na campanha.
        self.spells_select.disabled = not self._is_magic
        if not self._is_magic:
            self.spells = []
            self.spells_select.placeholder = (
                "6) Magias: só para classes com magia")

    def draft(self) -> dict:
        archetype = ARCHETYPES[self.version][self.archetype]
        attributes = build_attributes(self.preset, archetype["primary"])
        resources = derived_resources(
            self.version, self.archetype, attributes)
        return {
            "name": self.name, "concept": self.concept,
            "race": self.race,
            "story": self.story, "archetype": self.archetype,
            "preset": self.preset, "attributes": attributes,
            "skills": list(self.skills),
            "spells": list(self.spells) if self._is_magic else [],
            **resources,
        }

    def summary(self) -> str:
        draft = self.draft()
        archetype = ARCHETYPES[self.version][self.archetype]
        attrs = " • ".join(
            f"{ATTRIBUTES[key]} {value:+d}"
            for key, value in draft["attributes"].items())
        skills = (", ".join(SKILLS[key][0] for key in self.skills)
                  if self.skills else "nenhuma ainda (escolha 3)")
        resource = ""
        if draft["max_sanity"] is not None:
            resource = f" • Sanidade {draft['max_sanity']}"
        elif draft["max_mana"] is not None:
            resource = f" • Mana {draft['max_mana']}"
        spells = ""
        if self._is_magic:
            chosen = (", ".join(SPELLS[key][0] for key in self.spells)
                      if self.spells else "nenhuma ainda (escolha 2)")
            spells = f"\n• Magias: {chosen}"
        warning = ""
        if self.existing:
            warning = ("\n⚠️ Você já tem ficha nesta mesa "
                       f"(**{self.existing['name']}**). Confirmar "
                       "substitui a ficha atual.")
        identity = (f"**{self.name}** — {self.concept}" if self.name
                    else "ainda não preenchido (botão 1)")
        return (
            f"🎭 **Criação de ficha** — mesa #{self.table['id']} "
            f"({VERSIONS[self.version]['label']})\n"
            f"• Personagem: {identity}\n"
            f"• Raça: **{race_label(self.version, self.race)}** "
            f"(identidade, sem bônus mecânico)\n"
            f"• Arquétipo/classe: **{archetype['label']}**\n"
            f"• Atributos — etapa 4, botões no topo "
            f"({ATTRIBUTE_PRESETS[self.preset]['label']}): "
            f"{attrs}\n"
            f"• Perícias treinadas: {skills}\n"
            f"• Vida {draft['max_hp']}{resource}{spells}{warning}\n\n"
            f"Complete as etapas e confirme. A ficha pronta é "
            f"postada no canal privado da mesa.")

    async def interaction_check(self, interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "Só quem abriu a criação pode montar esta ficha.",
                ephemeral=True)
            return False
        return True

    async def refresh(self, interaction):
        self._sync_options()
        if interaction.response.is_done():
            await interaction.edit_original_response(
                content=self.summary(), view=self)
        else:
            await interaction.response.edit_message(
                content=self.summary(), view=self)

    async def _on_identity(self, interaction):
        await interaction.response.send_modal(
            CharacterIdentityModal(self))

    def _make_preset_callback(self, preset_key):
        async def callback(interaction):
            self.preset = preset_key
            await self.refresh(interaction)
        return callback

    async def _on_race(self, interaction):
        self.race = self.race_select.values[0]
        await self.refresh(interaction)

    async def _on_archetype(self, interaction):
        self.archetype = self.archetype_select.values[0]
        await self.refresh(interaction)

    async def _on_skills(self, interaction):
        self.skills = list(self.skills_select.values)
        await self.refresh(interaction)

    async def _on_spells(self, interaction):
        self.spells = list(self.spells_select.values)
        await self.refresh(interaction)

    async def _on_confirm(self, interaction):
        await self.cog.confirm_character(interaction, self)


class AccountView(discord.ui.View):
    """Conta do jogador: lista de fichas e detalhe ao selecionar.

    Tela efêmera e só do dono — a conta de um jogador nunca é
    mostrada para outro. Detalhe de personagem alheio continua
    só pelo /rpg ficha ver dentro da mesa.
    """

    def __init__(self, cog: "RpgManager", guild_id: int, user_id: int,
                 account: dict):
        super().__init__(timeout=600)
        self.cog = cog
        self.guild_id = guild_id
        self.user_id = user_id
        self.account = account
        self.select = discord.ui.Select(
            placeholder="Acesse um personagem para ver o detalhe",
            row=0)
        self.select.options = [
            discord.SelectOption(
                label=entry["character"]["name"][:100],
                value=str(entry["table"]["id"]),
                description=(
                    f"{race_label(entry['table']['version'], entry['character'].get('race'))}"
                    f" • nível {entry['character'].get('level') or 1}"
                    f" • {ARCHETYPES[entry['table']['version']][entry['character']['archetype']]['label']}"
                    f" • mesa #{entry['table']['id']}"
                )[:100])
            for entry in account["characters"][:25]]
        self.select.callback = self._on_select
        self.back_button = discord.ui.Button(
            label="Voltar à conta", emoji="↩️",
            style=discord.ButtonStyle.secondary, row=1, disabled=True)
        self.back_button.callback = self._on_back
        self.add_item(self.select)
        self.add_item(self.back_button)

    async def interaction_check(self, interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "A conta é só do dono dela.", ephemeral=True)
            return False
        return True

    async def _on_select(self, interaction):
        table_id = int(self.select.values[0])
        detail = await self.cog.get_account_character(
            self.guild_id, self.user_id, table_id)
        if detail is None:
            await interaction.response.send_message(
                "Esse personagem não está mais na sua conta.",
                ephemeral=True)
            return
        self.back_button.disabled = False
        await interaction.response.edit_message(
            embed=self.cog._account_detail_embed(detail), view=self)

    async def _on_back(self, interaction):
        self.account = await self.cog.get_account(
            self.guild_id, self.user_id)
        self.back_button.disabled = True
        await interaction.response.edit_message(
            embed=self.cog._account_embed(self.account), view=self)


class RpgManager(commands.Cog):
    """Mesas de RPG em grupo, com o Loki de mestre."""

    rpg_group = app_commands.Group(
        name="rpg",
        description="RPG em grupo com o Loki como mestre.",
    )

    ficha_group = app_commands.Group(
        name="ficha",
        description="Ficha de personagem da mesa de RPG.",
        parent=rpg_group,
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self):
        await self.create_tables()

    async def create_tables(self):
        await self.db.execute("""
            CREATE TABLE IF NOT EXISTS rpg_tables (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER,
                host_id INTEGER NOT NULL,
                version TEXT NOT NULL,
                max_players INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'lobby',
                created_at TEXT NOT NULL
            )
        """)
        await self.db.execute("""
            CREATE TABLE IF NOT EXISTS rpg_players (
                table_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                joined_at TEXT NOT NULL,
                character_name TEXT,
                character_concept TEXT,
                PRIMARY KEY (table_id, user_id)
            )
        """)
        await self.db.execute("""
            CREATE TABLE IF NOT EXISTS rpg_characters (
                table_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                concept TEXT NOT NULL,
                story TEXT,
                race TEXT NOT NULL DEFAULT 'humano',
                archetype TEXT NOT NULL,
                attributes TEXT NOT NULL,
                skills TEXT NOT NULL,
                hp INTEGER NOT NULL,
                max_hp INTEGER NOT NULL,
                sanity INTEGER,
                max_sanity INTEGER,
                mana INTEGER,
                max_mana INTEGER,
                spells TEXT NOT NULL DEFAULT '[]',
                xp INTEGER NOT NULL DEFAULT 0,
                level INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                PRIMARY KEY (table_id, user_id)
            )
        """)
        # Migração idempotente para bancos que já tinham a ficha
        # antes da progressão existir.
        columns = {
            row["name"] for row in await self.db.fetch_all(
                "PRAGMA table_info(rpg_characters)")
        }
        if "xp" not in columns:
            await self.db.execute(
                "ALTER TABLE rpg_characters "
                "ADD COLUMN xp INTEGER NOT NULL DEFAULT 0")
        if "level" not in columns:
            await self.db.execute(
                "ALTER TABLE rpg_characters "
                "ADD COLUMN level INTEGER NOT NULL DEFAULT 1")
        if "race" not in columns:
            # Fichas criadas antes da raça existir viram Humano.
            await self.db.execute(
                "ALTER TABLE rpg_characters "
                "ADD COLUMN race TEXT NOT NULL DEFAULT 'humano'")
        await self.db.execute(
            "UPDATE rpg_characters SET race = 'humano' "
            "WHERE race IS NULL OR race = ''")
        # Inventário: itens iguais (mesmo nome normalizado e tipo)
        # empilham na mesma linha, somando a quantidade.
        await self.db.execute("""
            CREATE TABLE IF NOT EXISTS rpg_character_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                name_key TEXT NOT NULL,
                description TEXT,
                quantity INTEGER NOT NULL DEFAULT 1,
                item_type TEXT NOT NULL DEFAULT 'comum',
                equip_slot TEXT,
                equipped_slot TEXT,
                effect TEXT,
                origin TEXT NOT NULL DEFAULT 'narrador',
                gained_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        item_columns = {
            row["name"] for row in await self.db.fetch_all(
                "PRAGMA table_info(rpg_character_items)")
        }
        for column in ("equip_slot", "equipped_slot", "effect"):
            if column not in item_columns:
                await self.db.execute(
                    f"ALTER TABLE rpg_character_items "
                    f"ADD COLUMN {column} TEXT")
        # Empilhar só na mochila; equipado é um item por slot.
        await self.db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_rpg_items_stack
            ON rpg_character_items (table_id, user_id, name_key, item_type)
            WHERE equipped_slot IS NULL
        """)
        await self.db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_rpg_items_equipped
            ON rpg_character_items (table_id, user_id, equipped_slot)
            WHERE equipped_slot IS NOT NULL
        """)
        # Livro-razão da jornada: append-only. Cada ganho, perda ou
        # mudança vira um registro; nada é apagado ou editado.
        await self.db.execute("""
            CREATE TABLE IF NOT EXISTS rpg_character_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                description TEXT NOT NULL,
                value INTEGER,
                origin TEXT NOT NULL DEFAULT 'narrador',
                created_at TEXT NOT NULL
            )
        """)
        await self.db.execute("""
            CREATE INDEX IF NOT EXISTS idx_rpg_events_character
            ON rpg_character_events (table_id, user_id, id)
        """)
        # Condições/efeitos ativos (ferido, amaldiçoado, abençoado…).
        # Remover desativa a linha; o histórico fica no livro-razão.
        await self.db.execute("""
            CREATE TABLE IF NOT EXISTS rpg_character_conditions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                name_key TEXT NOT NULL,
                description TEXT,
                duration TEXT,
                remaining INTEGER,
                origin TEXT NOT NULL DEFAULT 'narrador',
                active INTEGER NOT NULL DEFAULT 1,
                applied_at TEXT NOT NULL,
                removed_at TEXT,
                UNIQUE (table_id, user_id, name_key)
            )
        """)

    # ---------- lógica pura / banco (testável sem Discord) ----------

    async def _active_table_of_user(self, guild_id: int, user_id: int):
        return await self.db.fetch_one("""
            SELECT t.* FROM rpg_tables t
            INNER JOIN rpg_players p ON p.table_id = t.id
            WHERE t.guild_id = ? AND p.user_id = ?
              AND t.status IN ('lobby', 'playing')
            ORDER BY t.id DESC LIMIT 1
        """, (guild_id, user_id))

    async def get_table(self, table_id: int):
        return await self.db.fetch_one(
            "SELECT * FROM rpg_tables WHERE id = ?", (table_id,))

    async def get_table_by_channel(self, channel_id: int):
        return await self.db.fetch_one(
            "SELECT * FROM rpg_tables WHERE channel_id = ? "
            "AND status IN ('lobby', 'playing') ORDER BY id DESC LIMIT 1",
            (channel_id,))

    async def get_players(self, table_id: int):
        return await self.db.fetch_all(
            "SELECT * FROM rpg_players WHERE table_id = ? "
            "ORDER BY joined_at, user_id", (table_id,))

    async def create_table_record(self, guild_id, host_id, version,
                                  max_players) -> int:
        if version not in VERSIONS:
            raise RpgError("Versão de jogo inválida.")
        if not 2 <= max_players <= 6:
            raise RpgError("A mesa aceita de 2 a 6 jogadores.")
        if max_players < VERSIONS[version]["min_players"]:
            raise RpgError(
                f"{VERSIONS[version]['label']} precisa de pelo menos "
                f"{VERSIONS[version]['min_players']} vagas.")
        if await self._active_table_of_user(guild_id, host_id):
            raise RpgError(
                "Você já está numa mesa ativa neste servidor. "
                "Saia ou encerre ela antes de criar outra.")
        now = datetime.now(timezone.utc).isoformat()
        async with self.db.lock:
            try:
                await self.db.connection.execute("BEGIN IMMEDIATE")
                cursor = await self.db.connection.execute("""
                    INSERT INTO rpg_tables
                        (guild_id, host_id, version, max_players, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (guild_id, host_id, version, max_players, now))
                table_id = cursor.lastrowid
                await self.db.connection.execute("""
                    INSERT INTO rpg_players (table_id, user_id, joined_at)
                    VALUES (?, ?, ?)
                """, (table_id, host_id, now))
                await self.db.connection.commit()
            except Exception:
                await self.db.connection.rollback()
                raise
        return table_id

    async def create_table_with_players(
            self, guild_id, host_id, version, total_players, selected):
        """Cria a mesa já pronta, com todos os jogadores, em andamento.

        ``selected`` é a lista dos demais participantes como
        ``(user_id, is_bot)``. Valida quantidade exata conforme o
        total escolhido, mínimo da versão, duplicados, bots, o
        anfitrião repetido e ninguém já em mesa ativa.
        """
        if version not in VERSIONS:
            raise RpgError("Versão de jogo inválida.")
        if not 2 <= total_players <= 6:
            raise RpgError("A mesa aceita de 2 a 6 jogadores no total.")
        minimum = VERSIONS[version]["min_players"]
        if total_players < minimum:
            raise RpgError(
                f"{VERSIONS[version]['label']} precisa de pelo menos "
                f"{minimum} jogadores no total.")
        selected_ids = [user_id for user_id, _ in selected]
        if len(selected_ids) != total_players - 1:
            raise RpgError(
                f"Você escolheu {total_players} jogadores no total, "
                f"então selecione exatamente {total_players - 1} "
                f"outro(s) jogador(es) — foram {len(selected_ids)}.")
        if len(set(selected_ids)) != len(selected_ids):
            raise RpgError("Há jogador selecionado em duplicidade.")
        if host_id in selected_ids:
            raise RpgError(
                "Você já entra como anfitrião; não precisa se "
                "selecionar de novo.")
        if any(is_bot for _, is_bot in selected):
            raise RpgError("Bots não jogam: selecione só pessoas.")
        for user_id in [host_id, *selected_ids]:
            if await self._active_table_of_user(guild_id, user_id):
                who = ("Você já está" if user_id == host_id
                       else f"<@{user_id}> já está")
                raise RpgError(
                    f"{who} numa mesa ativa neste servidor. "
                    f"Encerre ou saia dela antes de começar outra.")
        now = datetime.now(timezone.utc).isoformat()
        async with self.db.lock:
            try:
                await self.db.connection.execute("BEGIN IMMEDIATE")
                cursor = await self.db.connection.execute("""
                    INSERT INTO rpg_tables
                        (guild_id, host_id, version, max_players,
                         status, created_at)
                    VALUES (?, ?, ?, ?, 'playing', ?)
                """, (guild_id, host_id, version, total_players, now))
                table_id = cursor.lastrowid
                await self.db.connection.executemany("""
                    INSERT INTO rpg_players (table_id, user_id, joined_at)
                    VALUES (?, ?, ?)
                """, [(table_id, user_id, now)
                      for user_id in [host_id, *selected_ids]])
                await self.db.connection.commit()
            except Exception:
                await self.db.connection.rollback()
                raise
        return table_id

    async def delete_table_record(self, table_id: int):
        """Desfaz a criação (ex.: sem permissão de criar canal)."""
        async with self.db.lock:
            try:
                await self.db.connection.execute("BEGIN IMMEDIATE")
                await self.db.connection.execute(
                    "DELETE FROM rpg_players WHERE table_id = ?", (table_id,))
                await self.db.connection.execute(
                    "DELETE FROM rpg_tables WHERE id = ?", (table_id,))
                await self.db.connection.commit()
            except Exception:
                await self.db.connection.rollback()
                raise

    async def set_channel(self, table_id: int, channel_id: int):
        await self.db.execute(
            "UPDATE rpg_tables SET channel_id = ? WHERE id = ?",
            (channel_id, table_id))

    async def join_table(self, guild_id, table_id, user_id):
        table = await self.get_table(table_id)
        if not table or table["guild_id"] != guild_id:
            raise RpgError("Essa mesa não existe neste servidor.")
        if table["status"] != "lobby":
            raise RpgError("Essa mesa já começou ou foi encerrada.")
        players = await self.get_players(table_id)
        if any(p["user_id"] == user_id for p in players):
            raise RpgError("Você já está nessa mesa.")
        if len(players) >= table["max_players"]:
            raise RpgError("A mesa está lotada.")
        if await self._active_table_of_user(guild_id, user_id):
            raise RpgError("Você já está em outra mesa ativa neste servidor.")
        await self.db.execute(
            "INSERT INTO rpg_players (table_id, user_id, joined_at) "
            "VALUES (?, ?, ?)",
            (table_id, user_id, datetime.now(timezone.utc).isoformat()))
        return table

    async def leave_table(self, guild_id, user_id):
        table = await self._active_table_of_user(guild_id, user_id)
        if not table:
            raise RpgError("Você não está em nenhuma mesa ativa.")
        if table["status"] != "lobby":
            raise RpgError(
                "A história já começou; sair no meio só com o anfitrião "
                "encerrando a mesa.")
        if table["host_id"] == user_id:
            raise RpgError(
                "Você é o anfitrião: use /rpg encerrar para fechar a mesa.")
        await self.db.execute(
            "DELETE FROM rpg_players WHERE table_id = ? AND user_id = ?",
            (table["id"], user_id))
        return table

    async def start_table(self, guild_id, user_id):
        table = await self._active_table_of_user(guild_id, user_id)
        if not table:
            raise RpgError("Você não está em nenhuma mesa ativa.")
        if table["host_id"] != user_id:
            raise RpgError("Só o anfitrião pode iniciar a história.")
        if table["status"] != "lobby":
            raise RpgError("Essa mesa já está em andamento.")
        players = await self.get_players(table["id"])
        minimum = VERSIONS[table["version"]]["min_players"]
        if len(players) < minimum:
            raise RpgError(
                f"Faltam jogadores: {VERSIONS[table['version']]['label']} "
                f"precisa de pelo menos {minimum} "
                f"(hoje são {len(players)}).")
        await self.db.execute(
            "UPDATE rpg_tables SET status = 'playing' WHERE id = ?",
            (table["id"],))
        return await self.get_table(table["id"]), players

    async def close_table(self, guild_id, user_id):
        table = await self._active_table_of_user(guild_id, user_id)
        if not table:
            raise RpgError("Você não está em nenhuma mesa ativa.")
        if table["host_id"] != user_id:
            raise RpgError("Só o anfitrião pode encerrar a mesa.")
        await self.db.execute(
            "UPDATE rpg_tables SET status = 'closed' WHERE id = ?",
            (table["id"],))
        return await self.get_table(table["id"])

    async def set_character(self, guild_id, user_id, name, concept):
        table = await self._active_table_of_user(guild_id, user_id)
        if not table:
            raise RpgError("Você não está em nenhuma mesa ativa.")
        await self.db.execute(
            "UPDATE rpg_players SET character_name = ?, "
            "character_concept = ? WHERE table_id = ? AND user_id = ?",
            (name.strip(), concept.strip(), table["id"], user_id))
        return table

    # ---------- ficha de personagem (lógica/banco) ----------

    @staticmethod
    def _character_from_row(row):
        if row is None:
            return None
        character = dict(row)
        character["attributes"] = json.loads(character["attributes"])
        character["skills"] = json.loads(character["skills"])
        character["spells"] = json.loads(character["spells"])
        if not character.get("race"):
            character["race"] = DEFAULT_RACE
        return character

    async def get_character(self, table_id, user_id):
        row = await self.db.fetch_one(
            "SELECT * FROM rpg_characters "
            "WHERE table_id = ? AND user_id = ?", (table_id, user_id))
        return self._character_from_row(row)

    async def create_character(self, guild_id, user_id, name, concept,
                               story, archetype_key, preset, skills,
                               spells, race=DEFAULT_RACE, replace=False):
        """Cria (ou substitui, com replace=True) a ficha do jogador.

        Uma ficha por jogador por mesa: sem replace, ficha existente
        bloqueia com aviso — substituir é decisão explícita na tela.
        """
        table = await self._active_table_of_user(guild_id, user_id)
        if not table:
            raise RpgError(
                "Você não está em nenhuma mesa ativa. "
                "Entre numa mesa antes de criar a ficha.")
        version = table["version"]
        name = (name or "").strip()
        concept = (concept or "").strip()
        story = (story or "").strip()
        if not name or len(name) > 40:
            raise RpgError("Dê um nome ao personagem (até 40 caracteres).")
        if not concept or len(concept) > 120:
            raise RpgError(
                "Descreva o conceito em poucas palavras (até 120).")
        if len(story) > 300:
            raise RpgError("A frase de história passa de 300 caracteres.")
        race = (race or DEFAULT_RACE).strip().lower()
        if race not in RACES[version]:
            raise RpgError(
                "Essa raça não existe nesta versão do jogo.")
        archetypes = ARCHETYPES[version]
        if archetype_key not in archetypes:
            raise RpgError(
                "Esse arquétipo/classe não existe nesta versão do jogo.")
        archetype = archetypes[archetype_key]
        if preset not in ATTRIBUTE_PRESETS:
            raise RpgError("Distribuição de atributos inválida.")
        skills = list(skills or [])
        if len(skills) != 3 or len(set(skills)) != 3:
            raise RpgError("Escolha exatamente 3 perícias treinadas.")
        if any(skill not in SKILLS for skill in skills):
            raise RpgError("Há perícia inválida na seleção.")
        spells = list(spells or [])
        if archetype["magic"]:
            if len(spells) != 2 or len(set(spells)) != 2:
                raise RpgError("Escolha exatamente 2 magias iniciais.")
            if any(spell not in SPELLS for spell in spells):
                raise RpgError("Há magia inválida na seleção.")
        elif spells:
            raise RpgError(
                "Esse arquétipo/classe não usa magia nesta versão.")
        existing = await self.get_character(table["id"], user_id)
        if existing and not replace:
            raise RpgError(
                f"Você já tem ficha nesta mesa (**{existing['name']}**). "
                "Para trocar, confirme a substituição na tela de "
                "criação.")
        attributes = build_attributes(preset, archetype["primary"])
        resources = derived_resources(version, archetype_key, attributes)
        now = datetime.now(timezone.utc).isoformat()
        async with self.db.lock:
            try:
                await self.db.connection.execute("BEGIN IMMEDIATE")
                await self.db.connection.execute("""
                    INSERT INTO rpg_characters (
                        table_id, user_id, name, concept, story, race,
                        archetype, attributes, skills, hp, max_hp,
                        sanity, max_sanity, mana, max_mana, spells,
                        xp, level, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?)
                    ON CONFLICT(table_id, user_id) DO UPDATE SET
                        name = excluded.name,
                        concept = excluded.concept,
                        story = excluded.story,
                        race = excluded.race,
                        archetype = excluded.archetype,
                        attributes = excluded.attributes,
                        skills = excluded.skills,
                        hp = excluded.hp, max_hp = excluded.max_hp,
                        sanity = excluded.sanity,
                        max_sanity = excluded.max_sanity,
                        mana = excluded.mana, max_mana = excluded.max_mana,
                        spells = excluded.spells,
                        xp = 0, level = 1,
                        created_at = excluded.created_at
                """, (
                    table["id"], user_id, name, concept, story or None,
                    race, archetype_key, json.dumps(attributes),
                    json.dumps(skills),
                    resources["max_hp"], resources["max_hp"],
                    resources["max_sanity"], resources["max_sanity"],
                    resources["max_mana"], resources["max_mana"],
                    json.dumps(spells), now))
                if existing:
                    # Personagem novo não herda mochila nem condições
                    # do anterior; o livro-razão, esse sim, é
                    # append-only e guarda a história inteira.
                    await self.db.connection.execute(
                        "DELETE FROM rpg_character_items "
                        "WHERE table_id = ? AND user_id = ?",
                        (table["id"], user_id))
                    await self.db.connection.execute(
                        "DELETE FROM rpg_character_conditions "
                        "WHERE table_id = ? AND user_id = ?",
                        (table["id"], user_id))
                await self._record_event_locked(
                    table["id"], user_id, "ficha",
                    (f"Ficha substituída: {existing['name']} → {name}."
                     if existing else
                     f"Ficha criada: {name}, "
                     f"{race_label(version, race)} "
                     f"{archetype['label']}."),
                    None, "sistema", now)
                # Mantém o resumo antigo (nome/conceito) em sincronia,
                # para status e rolagem continuarem enxergando o herói.
                await self.db.connection.execute(
                    "UPDATE rpg_players SET character_name = ?, "
                    "character_concept = ? "
                    "WHERE table_id = ? AND user_id = ?",
                    (name, concept, table["id"], user_id))
                await self.db.connection.commit()
            except Exception:
                await self.db.connection.rollback()
                raise
        return table, await self.get_character(table["id"], user_id)

    # ---------- jornada: motor de ganhos, perdas e registro ----------
    # API para o narrador IA e para ferramentas do anfitrião. Toda
    # mudança é validada, limitada, transacional e registrada no
    # livro-razão na mesma transação: ou acontece tudo, ou nada.

    @staticmethod
    def _clean_origin(origin) -> str:
        origin = _normalize(origin or "narrador").replace(" ", "_")
        if origin not in EVENT_ORIGINS:
            raise RpgError(
                "Origem inválida. Use: " + ", ".join(sorted(EVENT_ORIGINS)))
        return origin

    @staticmethod
    def _positive_amount(amount, label="quantidade") -> int:
        if not isinstance(amount, int) or isinstance(amount, bool) \
                or amount <= 0:
            raise RpgError(f"A {label} precisa ser um inteiro positivo.")
        return amount

    async def _record_event_locked(self, table_id, user_id, event_type,
                                   description, value, origin, now):
        """Grava no livro-razão. Quem chama detém trava e transação."""
        if event_type not in EVENT_TYPES:
            raise RpgError(f"Tipo de evento inválido: {event_type}")
        await self.db.connection.execute("""
            INSERT INTO rpg_character_events
                (table_id, user_id, event_type, description, value,
                 origin, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (table_id, user_id, event_type, description, value,
              origin, now))

    async def _character_for_update_locked(self, table_id, user_id):
        cursor = await self.db.connection.execute(
            "SELECT * FROM rpg_characters "
            "WHERE table_id = ? AND user_id = ?", (table_id, user_id))
        row = await cursor.fetchone()
        if row is None:
            raise RpgError(
                "Esse jogador ainda não tem ficha nesta mesa. "
                "Crie com `/rpg ficha criar`.")
        return self._character_from_row(row)

    async def _resolve_character(self, guild_id, user_id):
        """Mesa ativa + ficha do jogador, com validações de regra."""
        table = await self._active_table_of_user(guild_id, user_id)
        if not table:
            raise RpgError("Você não está em nenhuma mesa ativa.")
        character = await self.get_character(table["id"], user_id)
        if not character:
            raise RpgError(
                "Você ainda não tem ficha nesta mesa. "
                "Crie com `/rpg ficha criar`.")
        return table, character

    async def _mutate_character(self, table_id, user_id, mutate):
        """Roda ``mutate(character, now)`` sob trava e transação.

        ``mutate`` usa ``self.db.connection`` e
        ``_record_event_locked``; o retorno dele é o retorno daqui,
        já com o commit feito. RpgError faz rollback sem gravar nada.
        """
        now = datetime.now(timezone.utc).isoformat()
        async with self.db.lock:
            try:
                await self.db.connection.execute("BEGIN IMMEDIATE")
                character = await self._character_for_update_locked(
                    table_id, user_id)
                result = await mutate(character, now)
                await self.db.connection.commit()
            except Exception:
                await self.db.connection.rollback()
                raise
        return result

    async def ganhar_item(self, guild_id, user_id, name, quantity=1,
                          item_type="comum", description="",
                          origin="narrador", slot=None, effect=""):
        """Dá um item ao personagem; iguais empilham na mochila.

        ``slot`` declara onde o item equipa (arma_principal,
        arma_secundaria, armadura ou acessorio); sem slot, o item
        é só de mochila. ``effect`` é o bônus simples registrado
        (ex.: "+1 de defesa"), sem sistema de combate por enquanto.
        """
        table, _ = await self._resolve_character(guild_id, user_id)
        return await self._ganhar_item_table(
            table["id"], user_id, name, quantity, item_type,
            description, origin, slot, effect)

    async def _ganhar_item_table(self, table_id, user_id, name,
                                 quantity=1, item_type="comum",
                                 description="", origin="narrador",
                                 slot=None, effect=""):
        name = (name or "").strip()
        if not name or len(name) > 80:
            raise RpgError("Dê um nome ao item (até 80 caracteres).")
        quantity = self._positive_amount(quantity)
        item_type = _normalize(item_type or "comum")
        if item_type not in ITEM_TYPES:
            raise RpgError(
                "Tipo de item inválido. Use: "
                + ", ".join(ITEM_TYPES))
        description = (description or "").strip()[:300] or None
        origin = self._clean_origin(origin)
        name_key = _normalize(name)
        equip_slot = normalize_slot(slot) if slot else None
        if slot and equip_slot is None:
            raise RpgError(
                "Slot inválido. Use: arma_principal, arma_secundaria, "
                "armadura ou acessorio.")
        effect = (effect or "").strip()[:120] or None

        async def mutate(character, now):
            await self.db.connection.execute("""
                INSERT INTO rpg_character_items
                    (table_id, user_id, name, name_key, description,
                     quantity, item_type, equip_slot, effect, origin,
                     gained_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(table_id, user_id, name_key, item_type)
                    WHERE equipped_slot IS NULL
                DO UPDATE SET
                    quantity = quantity + excluded.quantity,
                    description = COALESCE(excluded.description,
                                           description),
                    equip_slot = COALESCE(excluded.equip_slot,
                                          equip_slot),
                    effect = COALESCE(excluded.effect, effect),
                    origin = excluded.origin,
                    updated_at = excluded.updated_at
            """, (table_id, user_id, name, name_key, description,
                  quantity, item_type, equip_slot, effect, origin,
                  now, now))
            await self._record_event_locked(
                table_id, user_id, "item_ganho",
                f"Ganhou {quantity}× {name} "
                f"({ITEM_TYPES[item_type].lower()}).",
                quantity, origin, now)
            cursor = await self.db.connection.execute(
                "SELECT * FROM rpg_character_items WHERE table_id = ? "
                "AND user_id = ? AND name_key = ? AND item_type = ? "
                "AND equipped_slot IS NULL",
                (table_id, user_id, name_key, item_type))
            return dict(await cursor.fetchone())

        return await self._mutate_character(table_id, user_id, mutate)

    async def perder_item(self, guild_id, user_id, name, quantity=1,
                          origin="narrador", usado=False):
        """Remove/usar item da mochila; quantidade nunca fica negativa."""
        table, _ = await self._resolve_character(guild_id, user_id)
        return await self._perder_item_table(
            table["id"], user_id, name, quantity, origin, usado)

    async def usar_item(self, guild_id, user_id, name, quantity=1,
                        origin="narrador"):
        return await self.perder_item(
            guild_id, user_id, name, quantity, origin, usado=True)

    async def _perder_item_table(self, table_id, user_id, name,
                                 quantity=1, origin="narrador",
                                 usado=False):
        name = (name or "").strip()
        quantity = self._positive_amount(quantity)
        origin = self._clean_origin(origin)
        name_key = _normalize(name)

        async def mutate(character, now):
            cursor = await self.db.connection.execute(
                "SELECT * FROM rpg_character_items WHERE table_id = ? "
                "AND user_id = ? AND name_key = ? AND quantity > 0 "
                "AND equipped_slot IS NULL "
                "ORDER BY id LIMIT 1", (table_id, user_id, name_key))
            item = await cursor.fetchone()
            if item is None:
                raise RpgError(f"**{name}** não está na mochila.")
            if quantity > item["quantity"]:
                raise RpgError(
                    f"Você só tem {item['quantity']}× {item['name']}.")
            remaining = item["quantity"] - quantity
            if remaining:
                await self.db.connection.execute(
                    "UPDATE rpg_character_items SET quantity = ?, "
                    "updated_at = ? WHERE id = ?",
                    (remaining, now, item["id"]))
            else:
                await self.db.connection.execute(
                    "DELETE FROM rpg_character_items WHERE id = ?",
                    (item["id"],))
            await self._record_event_locked(
                table_id, user_id,
                "item_usado" if usado else "item_perdido",
                f"{'Usou' if usado else 'Perdeu'} "
                f"{quantity}× {item['name']}.",
                -quantity, origin, now)
            return {**dict(item), "quantity": remaining}

        return await self._mutate_character(table_id, user_id, mutate)

    async def _return_to_backpack_locked(self, table_id, user_id,
                                         item, now):
        """Devolve um item equipado à mochila, empilhando se já houver."""
        cursor = await self.db.connection.execute(
            "SELECT * FROM rpg_character_items WHERE table_id = ? "
            "AND user_id = ? AND name_key = ? AND item_type = ? "
            "AND equipped_slot IS NULL",
            (table_id, user_id, item["name_key"], item["item_type"]))
        stack = await cursor.fetchone()
        if stack is not None:
            await self.db.connection.execute(
                "UPDATE rpg_character_items SET quantity = quantity + 1, "
                "updated_at = ? WHERE id = ?", (now, stack["id"]))
            await self.db.connection.execute(
                "DELETE FROM rpg_character_items WHERE id = ?",
                (item["id"],))
        else:
            await self.db.connection.execute(
                "UPDATE rpg_character_items SET equipped_slot = NULL, "
                "updated_at = ? WHERE id = ?", (now, item["id"]))

    async def equipar_item(self, guild_id, user_id, name, slot=None,
                           origin="sistema"):
        """Equipa um item da mochila no slot dele; troca devolve o antigo."""
        table, _ = await self._resolve_character(guild_id, user_id)
        origin = self._clean_origin(origin)
        name_key = _normalize(name or "")
        requested = normalize_slot(slot) if slot else None
        if slot and requested is None:
            raise RpgError(
                "Slot inválido. Use: arma_principal, arma_secundaria, "
                "armadura, acessorio_1 ou acessorio_2.")

        async def mutate(character, now):
            cursor = await self.db.connection.execute(
                "SELECT * FROM rpg_character_items WHERE table_id = ? "
                "AND user_id = ? AND name_key = ? AND quantity > 0 "
                "AND equipped_slot IS NULL ORDER BY id LIMIT 1",
                (table["id"], user_id, name_key))
            item = await cursor.fetchone()
            if item is None:
                raise RpgError(
                    f"**{(name or '').strip()}** não está na mochila.")
            fits = item["equip_slot"]
            if not fits:
                raise RpgError(
                    f"**{item['name']}** não é equipável; "
                    "ele vive na mochila.")
            # Acessório genérico entra no slot pedido ou no primeiro livre.
            if fits == "acessorio":
                candidates = (
                    [requested] if requested in
                    ("acessorio_1", "acessorio_2")
                    else ["acessorio_1", "acessorio_2"])
                if requested and requested not in candidates:
                    raise RpgError(
                        f"**{item['name']}** é acessório; não entra em "
                        f"{EQUIPMENT_SLOTS.get(requested, requested)}.")
            else:
                if requested and requested != fits:
                    raise RpgError(
                        f"**{item['name']}** entra em "
                        f"{EQUIPMENT_SLOTS[fits]}, não em "
                        f"{EQUIPMENT_SLOTS.get(requested, requested)}.")
                candidates = [fits]
            target = candidates[-1]
            previous = None
            for candidate in candidates:
                cursor = await self.db.connection.execute(
                    "SELECT * FROM rpg_character_items "
                    "WHERE table_id = ? AND user_id = ? "
                    "AND equipped_slot = ?",
                    (table["id"], user_id, candidate))
                occupied = await cursor.fetchone()
                if occupied is None:
                    target, previous = candidate, None
                    break
                target, previous = candidate, occupied
            if previous is not None:
                await self._return_to_backpack_locked(
                    table["id"], user_id, previous, now)
                await self._record_event_locked(
                    table["id"], user_id, "item_desequipado",
                    f"Desequipou {previous['name']} "
                    f"({EQUIPMENT_SLOTS[target]}), de volta à mochila.",
                    None, origin, now)
            if item["quantity"] > 1:
                await self.db.connection.execute(
                    "UPDATE rpg_character_items "
                    "SET quantity = quantity - 1, updated_at = ? "
                    "WHERE id = ?", (now, item["id"]))
                cursor = await self.db.connection.execute("""
                    INSERT INTO rpg_character_items
                        (table_id, user_id, name, name_key, description,
                         quantity, item_type, equip_slot, equipped_slot,
                         effect, origin, gained_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
                """, (table["id"], user_id, item["name"],
                      item["name_key"], item["description"],
                      item["item_type"], item["equip_slot"], target,
                      item["effect"], item["origin"],
                      item["gained_at"], now))
                equipped_id = cursor.lastrowid
            else:
                await self.db.connection.execute(
                    "UPDATE rpg_character_items SET equipped_slot = ?, "
                    "updated_at = ? WHERE id = ?",
                    (target, now, item["id"]))
                equipped_id = item["id"]
            await self._record_event_locked(
                table["id"], user_id, "item_equipado",
                f"Equipou {item['name']} em {EQUIPMENT_SLOTS[target]}"
                + (f" ({item['effect']})" if item["effect"] else "")
                + ".",
                None, origin, now)
            cursor = await self.db.connection.execute(
                "SELECT * FROM rpg_character_items WHERE id = ?",
                (equipped_id,))
            return {**dict(await cursor.fetchone()),
                    "replaced": (previous["name"]
                                 if previous is not None else None)}

        return await self._mutate_character(table["id"], user_id, mutate)

    async def desequipar_item(self, guild_id, user_id, slot,
                              origin="sistema"):
        """Tira o item do slot e devolve à mochila."""
        table, _ = await self._resolve_character(guild_id, user_id)
        origin = self._clean_origin(origin)
        target = normalize_slot(slot)
        if target not in EQUIPMENT_SLOTS:
            raise RpgError(
                "Slot inválido. Use: arma_principal, arma_secundaria, "
                "armadura, acessorio_1 ou acessorio_2.")

        async def mutate(character, now):
            cursor = await self.db.connection.execute(
                "SELECT * FROM rpg_character_items WHERE table_id = ? "
                "AND user_id = ? AND equipped_slot = ?",
                (table["id"], user_id, target))
            item = await cursor.fetchone()
            if item is None:
                raise RpgError(
                    f"O slot {EQUIPMENT_SLOTS[target]} já está vazio.")
            await self._return_to_backpack_locked(
                table["id"], user_id, item, now)
            await self._record_event_locked(
                table["id"], user_id, "item_desequipado",
                f"Desequipou {item['name']} "
                f"({EQUIPMENT_SLOTS[target]}), de volta à mochila.",
                None, origin, now)
            return {"name": item["name"], "slot": target}

        return await self._mutate_character(table["id"], user_id, mutate)

    async def get_equipment(self, table_id, user_id):
        """Slots ocupados: {slot: item} só com os preenchidos."""
        rows = await self.db.fetch_all(
            "SELECT * FROM rpg_character_items WHERE table_id = ? "
            "AND user_id = ? AND equipped_slot IS NOT NULL",
            (table_id, user_id))
        return {row["equipped_slot"]: dict(row) for row in rows}

    async def ganhar_xp(self, guild_id, user_id, amount,
                        origin="narrador", description=""):
        """XP do personagem (separado do servidor), com nível registrado."""
        table, _ = await self._resolve_character(guild_id, user_id)
        amount = self._positive_amount(amount, "quantidade de XP")
        origin = self._clean_origin(origin)
        description = (description or "").strip()[:300]

        async def mutate(character, now):
            old_level = character["level"]
            new_xp = character["xp"] + amount
            new_level = level_from_xp(new_xp)
            await self.db.connection.execute(
                "UPDATE rpg_characters SET xp = ?, level = ? "
                "WHERE table_id = ? AND user_id = ?",
                (new_xp, new_level, table["id"], user_id))
            await self._record_event_locked(
                table["id"], user_id, "xp",
                description or f"Ganhou {amount} XP de jornada.",
                amount, origin, now)
            if new_level > old_level:
                await self._record_event_locked(
                    table["id"], user_id, "nivel",
                    f"{character['name']} alcançou o nível {new_level}!",
                    new_level, origin, now)
            return {"xp": new_xp, "level": new_level,
                    "level_up": new_level > old_level,
                    "old_level": old_level}

        return await self._mutate_character(table["id"], user_id, mutate)

    async def _adjust_resource(self, guild_id, user_id, field,
                               max_field, delta, event_type,
                               origin, description, missing_message):
        table, _ = await self._resolve_character(guild_id, user_id)
        origin = self._clean_origin(origin)

        async def mutate(character, now):
            if character[max_field] is None:
                raise RpgError(missing_message)
            old = character[field]
            new = max(0, min(character[max_field], old + delta))
            actual = new - old
            await self.db.connection.execute(
                f"UPDATE rpg_characters SET {field} = ? "
                "WHERE table_id = ? AND user_id = ?",
                (new, table["id"], user_id))
            await self._record_event_locked(
                table["id"], user_id, event_type,
                description, actual, origin, now)
            return {"field": field, "old": old, "new": new,
                    "max": character[max_field], "delta": actual}

        return await self._mutate_character(table["id"], user_id, mutate)

    async def aplicar_dano(self, guild_id, user_id, amount,
                           origin="combate", description=""):
        amount = self._positive_amount(amount, "quantidade de dano")
        return await self._adjust_resource(
            guild_id, user_id, "hp", "max_hp", -amount, "dano",
            origin, (description or "").strip()[:300]
            or f"Sofreu {amount} de dano.",
            "Personagem sem Vida definida.")

    async def curar(self, guild_id, user_id, amount,
                    origin="narrador", description=""):
        amount = self._positive_amount(amount, "quantidade de cura")
        return await self._adjust_resource(
            guild_id, user_id, "hp", "max_hp", amount, "cura",
            origin, (description or "").strip()[:300]
            or f"Recuperou {amount} de Vida.",
            "Personagem sem Vida definida.")

    async def perder_sanidade(self, guild_id, user_id, amount,
                              origin="narrador", description=""):
        amount = self._positive_amount(amount, "perda de sanidade")
        return await self._adjust_resource(
            guild_id, user_id, "sanity", "max_sanity", -amount,
            "sanidade", origin, (description or "").strip()[:300]
            or f"Perdeu {amount} de Sanidade.",
            "Sanidade só existe na versão one-shot paranormal.")

    async def recuperar_sanidade(self, guild_id, user_id, amount,
                                 origin="narrador", description=""):
        amount = self._positive_amount(amount, "recuperação de sanidade")
        return await self._adjust_resource(
            guild_id, user_id, "sanity", "max_sanity", amount,
            "sanidade", origin, (description or "").strip()[:300]
            or f"Recuperou {amount} de Sanidade.",
            "Sanidade só existe na versão one-shot paranormal.")

    async def gastar_mana(self, guild_id, user_id, amount,
                          origin="narrador", description=""):
        amount = self._positive_amount(amount, "gasto de mana")
        return await self._adjust_resource(
            guild_id, user_id, "mana", "max_mana", -amount, "mana",
            origin, (description or "").strip()[:300]
            or f"Gastou {amount} de Mana.",
            "Esse personagem não usa Mana.")

    async def recuperar_mana(self, guild_id, user_id, amount,
                             origin="narrador", description=""):
        amount = self._positive_amount(amount, "recuperação de mana")
        return await self._adjust_resource(
            guild_id, user_id, "mana", "max_mana", amount, "mana",
            origin, (description or "").strip()[:300]
            or f"Recuperou {amount} de Mana.",
            "Esse personagem não usa Mana.")

    async def registrar_evento(self, guild_id, user_id, event_type,
                               description, value=None,
                               origin="narrador"):
        """Registro livre no livro-razão (pista, conquista, fragmentos…)."""
        table, _ = await self._resolve_character(guild_id, user_id)
        event_type = _normalize(event_type or "")
        if event_type not in EVENT_TYPES:
            raise RpgError(
                "Tipo de evento inválido. Use: "
                + ", ".join(sorted(EVENT_TYPES)))
        description = (description or "").strip()
        if not description or len(description) > 300:
            raise RpgError("Descreva o acontecimento (até 300 caracteres).")
        origin = self._clean_origin(origin)

        async def mutate(character, now):
            await self._record_event_locked(
                table["id"], user_id, event_type, description,
                value, origin, now)
            return {"event_type": event_type,
                    "description": description, "value": value}

        return await self._mutate_character(table["id"], user_id, mutate)

    async def registrar_pista(self, guild_id, user_id, description,
                              origin="narrador"):
        return await self.registrar_evento(
            guild_id, user_id, "pista", description, origin=origin)

    async def registrar_conquista(self, guild_id, user_id, description,
                                  origin="narrador"):
        return await self.registrar_evento(
            guild_id, user_id, "conquista", description, origin=origin)

    async def ganhar_fragmentos(self, guild_id, user_id, amount,
                                origin="quest", description=""):
        amount = self._positive_amount(amount, "quantidade de fragmentos")
        return await self.registrar_evento(
            guild_id, user_id, "fragmentos",
            (description or "").strip()[:300]
            or f"Ganhou {amount} Fragmentos do Caos na jornada.",
            value=amount, origin=origin)

    async def aplicar_condicao(self, guild_id, user_id, name,
                               description="", duration=None,
                               remaining=None, origin="narrador"):
        table, _ = await self._resolve_character(guild_id, user_id)
        name = (name or "").strip()
        if not name or len(name) > 60:
            raise RpgError("Dê um nome à condição (até 60 caracteres).")
        if remaining is not None:
            remaining = self._positive_amount(remaining, "duração restante")
        origin = self._clean_origin(origin)
        description = (description or "").strip()[:300] or None
        duration = (str(duration).strip()[:60] if duration else None)
        name_key = _normalize(name)

        async def mutate(character, now):
            await self.db.connection.execute("""
                INSERT INTO rpg_character_conditions
                    (table_id, user_id, name, name_key, description,
                     duration, remaining, origin, active, applied_at,
                     removed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, NULL)
                ON CONFLICT(table_id, user_id, name_key) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description,
                    duration = excluded.duration,
                    remaining = excluded.remaining,
                    origin = excluded.origin,
                    active = 1,
                    applied_at = excluded.applied_at,
                    removed_at = NULL
            """, (table["id"], user_id, name, name_key, description,
                  duration, remaining, origin, now))
            await self._record_event_locked(
                table["id"], user_id, "condicao",
                f"Condição aplicada: {name}"
                + (f" ({duration})" if duration else "") + ".",
                remaining, origin, now)
            cursor = await self.db.connection.execute(
                "SELECT * FROM rpg_character_conditions "
                "WHERE table_id = ? AND user_id = ? AND name_key = ?",
                (table["id"], user_id, name_key))
            return dict(await cursor.fetchone())

        return await self._mutate_character(table["id"], user_id, mutate)

    async def remover_condicao(self, guild_id, user_id, name,
                               origin="narrador"):
        table, _ = await self._resolve_character(guild_id, user_id)
        origin = self._clean_origin(origin)
        name_key = _normalize(name or "")

        async def mutate(character, now):
            cursor = await self.db.connection.execute(
                "UPDATE rpg_character_conditions "
                "SET active = 0, removed_at = ? "
                "WHERE table_id = ? AND user_id = ? AND name_key = ? "
                "AND active = 1", (now, table["id"], user_id, name_key))
            if cursor.rowcount != 1:
                raise RpgError(
                    f"Condição **{(name or '').strip()}** não está ativa.")
            await self._record_event_locked(
                table["id"], user_id, "condicao",
                f"Condição removida: {(name or '').strip()}.",
                None, origin, now)
            return {"name": (name or "").strip(), "active": False}

        return await self._mutate_character(table["id"], user_id, mutate)

    async def get_inventory(self, table_id, user_id):
        """Itens guardados na mochila (equipados ficam em get_equipment)."""
        rows = await self.db.fetch_all(
            "SELECT * FROM rpg_character_items WHERE table_id = ? "
            "AND user_id = ? AND quantity > 0 "
            "AND equipped_slot IS NULL "
            "ORDER BY item_type, name", (table_id, user_id))
        return [dict(row) for row in rows]

    async def get_conditions(self, table_id, user_id):
        rows = await self.db.fetch_all(
            "SELECT * FROM rpg_character_conditions WHERE table_id = ? "
            "AND user_id = ? AND active = 1 ORDER BY applied_at, id",
            (table_id, user_id))
        return [dict(row) for row in rows]

    async def get_journey(self, table_id, user_id, limit=15):
        rows = await self.db.fetch_all(
            "SELECT * FROM rpg_character_events WHERE table_id = ? "
            "AND user_id = ? ORDER BY id DESC LIMIT ?",
            (table_id, user_id, max(1, min(int(limit), 50))))
        return [dict(row) for row in rows]

    # ---------- conta do jogador (leitura, fontes existentes) ----------

    async def get_account(self, guild_id, user_id):
        """Resumo da conta + fichas do usuário em todas as mesas.

        Nível/patente, XP, Fragmentos e guilda vêm das tabelas que
        já são a fonte (member_xp, fragment_wallets, guild_members);
        aqui só se lê, nada é duplicado.
        """
        xp_row = await self.db.fetch_one(
            "SELECT xp FROM member_xp WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id))
        total_xp = xp_row["xp"] if xp_row else 0
        level = calculate_level(total_xp)
        fragments = await self.db.get_fragment_balance(guild_id, user_id)
        guild_row = await self.db.fetch_one("""
            SELECT g.name, g.tag, gm.role
            FROM guild_members gm
            INNER JOIN guilds g ON g.id = gm.guild_id
            WHERE gm.server_id = ? AND gm.user_id = ?
        """, (guild_id, user_id))
        rows = await self.db.fetch_all("""
            SELECT c.*, t.guild_id AS table_guild_id,
                   t.version AS table_version,
                   t.status AS table_status,
                   t.channel_id AS table_channel_id,
                   t.host_id AS table_host_id,
                   t.max_players AS table_max_players,
                   t.created_at AS table_created_at
            FROM rpg_characters c
            INNER JOIN rpg_tables t ON t.id = c.table_id
            WHERE t.guild_id = ? AND c.user_id = ?
            ORDER BY CASE t.status
                         WHEN 'playing' THEN 0
                         WHEN 'lobby' THEN 1 ELSE 2 END,
                     t.id DESC
        """, (guild_id, user_id))
        characters = []
        for row in rows:
            data = dict(row)
            table = {
                "id": data.pop("table_id"),
                "guild_id": data.pop("table_guild_id"),
                "version": data.pop("table_version"),
                "status": data.pop("table_status"),
                "channel_id": data.pop("table_channel_id"),
                "host_id": data.pop("table_host_id"),
                "max_players": data.pop("table_max_players"),
                "created_at": data.pop("table_created_at"),
            }
            characters.append({
                "table": table,
                "character": self._character_from_row(data),
            })
        return {
            "guild_id": guild_id,
            "user_id": user_id,
            "xp": total_xp,
            "level": level,
            "rank": get_rank_name(level),
            "fragments": fragments,
            "guild": dict(guild_row) if guild_row else None,
            "characters": characters,
        }

    async def get_account_character(self, guild_id, user_id, table_id):
        """Detalhe de um personagem da conta, só do dono.

        A ficha precisa ser do usuário e a mesa, deste servidor;
        personagem de outro jogador não abre por aqui.
        """
        table = await self.get_table(table_id)
        if not table or table["guild_id"] != guild_id:
            return None
        character = await self.get_character(table_id, user_id)
        if not character:
            return None
        return {
            "table": table,
            "character": character,
            "conditions": await self.get_conditions(table_id, user_id),
            "inventory": await self.get_inventory(table_id, user_id),
            "equipment": await self.get_equipment(table_id, user_id),
            "journey": await self.get_journey(table_id, user_id, limit=8),
        }

    # ---------- camada Discord ----------

    def _table_embed(self, table, players) -> discord.Embed:
        info = VERSIONS[table["version"]]
        embed = discord.Embed(
            title=f"{info['emoji']} Mesa de RPG #{table['id']} — {info['label']}",
            description=info["description"],
            color=discord.Color.dark_purple(),
        )
        embed.add_field(name="Estado",
                        value=STATUS_LABELS.get(table["status"], table["status"]),
                        inline=True)
        embed.add_field(
            name="Jogadores",
            value=f"{len(players)}/{table['max_players']} "
                  f"(mínimo {info['min_players']})",
            inline=True)
        lines = []
        for player in players:
            crown = " 👑" if player["user_id"] == table["host_id"] else ""
            character = ""
            if player["character_name"]:
                character = f" — **{player['character_name']}**"
                if player["character_concept"]:
                    character += f" ({player['character_concept']})"
            lines.append(f"<@{player['user_id']}>{crown}{character}")
        embed.add_field(name="Na mesa", value="\n".join(lines) or "—",
                        inline=False)
        return embed

    def _character_embed(self, table, character,
                         conditions=None, inventory=None,
                         equipment=None) -> discord.Embed:
        archetype = ARCHETYPES[table["version"]][character["archetype"]]
        embed = discord.Embed(
            title=f"🎭 {character['name']} — {archetype['label']}",
            description=character["concept"],
            color=discord.Color.dark_purple(),
        )
        embed.add_field(
            name="Raça",
            value=(f"{race_label(table['version'], character.get('race'))} "
                   "(identidade, sem bônus mecânico)"),
            inline=True)
        embed.add_field(
            name="Arquétipo/classe", value=archetype["label"],
            inline=True)
        if character["story"]:
            embed.add_field(name="História / medo / vínculo",
                            value=character["story"], inline=False)
        embed.add_field(
            name="Atributos",
            value=" • ".join(
                f"{ATTRIBUTES[key]} {value:+d}"
                for key, value in character["attributes"].items()),
            inline=False)
        embed.add_field(
            name="Perícias treinadas (+2)",
            value=", ".join(
                f"{SKILLS[key][0]} ({ATTRIBUTES[SKILLS[key][1]]})"
                for key in character["skills"]) or "—",
            inline=False)
        resources = f"❤️ Vida {character['hp']}/{character['max_hp']}"
        if character["max_sanity"] is not None:
            resources += (f" • 🧠 Sanidade "
                          f"{character['sanity']}/{character['max_sanity']}")
        if character["max_mana"] is not None:
            resources += (f" • 🔮 Mana "
                          f"{character['mana']}/{character['max_mana']}")
        embed.add_field(name="Recursos", value=resources, inline=False)
        level, current, needed = xp_progress(character.get("xp") or 0)
        embed.add_field(
            name="Progressão da jornada",
            value=f"⭐ Nível {level} • {current}/{needed} XP "
                  f"para o próximo (total {character.get('xp') or 0})",
            inline=False)
        if conditions:
            embed.add_field(
                name="Condições ativas",
                value=", ".join(
                    c["name"] + (f" ({c['duration']})"
                                 if c.get("duration") else "")
                    for c in conditions),
                inline=False)
        if equipment:
            lines = []
            for slot, label in EQUIPMENT_SLOTS.items():
                item = equipment.get(slot)
                if item:
                    line = f"{label}: **{item['name']}**"
                    if item.get("effect"):
                        line += f" ({item['effect']})"
                    lines.append(line)
            if lines:
                embed.add_field(name="⚔️ Equipamento",
                                value="\n".join(lines), inline=False)
        if inventory is not None:
            summary = ", ".join(
                f"{item['quantity']}× {item['name']}"
                for item in inventory[:8]) or "mochila vazia"
            if len(inventory) > 8:
                summary += f" e mais {len(inventory) - 8} item(ns)"
            embed.add_field(name="🎒 Mochila", value=summary,
                            inline=False)
        if character["spells"]:
            embed.add_field(
                name="Magias",
                value=", ".join(SPELLS[key][0]
                                for key in character["spells"]),
                inline=False)
        embed.set_footer(
            text=f"Mesa #{table['id']} • jogador <@{character['user_id']}>")
        return embed

    def _account_embed(self, account) -> discord.Embed:
        embed = discord.Embed(
            title="👤 Minha conta — Jornada do Caos",
            description="Só você vê esta tela.",
            color=discord.Color.dark_purple())
        embed.add_field(
            name="Patente",
            value=f"**{account['rank']}** • nível {account['level']}",
            inline=True)
        embed.add_field(name="XP do servidor",
                        value=f"{account['xp']:,}".replace(",", "."),
                        inline=True)
        embed.add_field(
            name="Fragmentos do Caos",
            value=f"💠 {account['fragments']:,}".replace(",", "."),
            inline=True)
        guild = account["guild"]
        embed.add_field(
            name="Guilda",
            value=(f"**[{guild['tag']}] {guild['name']}** "
                   f"({guild['role']})" if guild
                   else "nenhuma ainda — nível 15 e 500 fragmentos "
                        "fundam a primeira"),
            inline=False)
        characters = account["characters"]
        if not characters:
            embed.add_field(
                name="🎭 Minhas fichas",
                value="Nenhuma ficha criada ainda. Monte uma mesa com "
                      "`/rpg jogar` e crie o personagem com "
                      "`/rpg ficha criar` — ele aparece aqui.",
                inline=False)
        else:
            lines = []
            for entry in characters:
                table, character = entry["table"], entry["character"]
                archetype = ARCHETYPES[table["version"]][
                    character["archetype"]]["label"]
                lines.append(
                    f"**{character['name']}** — "
                    f"{race_label(table['version'], character.get('race'))}"
                    f" • nível {character.get('level') or 1} • "
                    f"{archetype} • "
                    f"{VERSIONS[table['version']]['label']} • "
                    f"mesa #{table['id']} "
                    f"({STATUS_LABELS.get(table['status'], table['status'])})")
            embed.add_field(
                name=f"🎭 Minhas fichas ({len(characters)})",
                value="\n".join(lines)[:1024], inline=False)
            embed.set_footer(
                text="Selecione um personagem abaixo para o detalhe.")
        return embed

    def _account_detail_embed(self, detail) -> discord.Embed:
        table, character = detail["table"], detail["character"]
        embed = self._character_embed(
            table, character, detail["conditions"],
            detail["inventory"], detail["equipment"])
        embed.title = f"🎭 {character['name']} — detalhe da conta"
        journey = detail["journey"]
        if journey:
            embed.add_field(
                name="📖 Últimos registros da jornada",
                value="\n".join(
                    f"{EVENT_LABELS.get(e['event_type'], e['event_type'])}: "
                    f"{e['description']}" for e in journey)[:1024],
                inline=False)
        embed.set_footer(
            text=(f"Mesa #{table['id']} • "
                  f"{VERSIONS[table['version']]['label']} • "
                  f"{STATUS_LABELS.get(table['status'], table['status'])}"))
        return embed

    async def confirm_character(self, interaction, view):
        """Confirmação da tela de ficha: salva e posta no canal da mesa."""
        draft = view.draft()
        try:
            table, character = await self.create_character(
                interaction.guild_id, interaction.user.id,
                draft["name"], draft["concept"], draft["story"],
                draft["archetype"], draft["preset"], draft["skills"],
                draft["spells"], race=draft["race"],
                replace=bool(view.existing))
        except RpgError as error:
            await interaction.response.send_message(
                str(error), ephemeral=True)
            return
        embed = self._character_embed(table, character)
        channel = interaction.guild.get_channel(table["channel_id"])
        posted = False
        if channel is not None:
            try:
                await channel.send(
                    f"🎭 {interaction.user.mention} entrou para a "
                    f"história como **{character['name']}**!",
                    embed=embed)
                posted = True
            except discord.HTTPException:
                logger.warning(
                    "Não consegui postar a ficha no canal da mesa %s.",
                    table["id"])
        view.stop()
        await interaction.response.edit_message(
            content=(
                f"✅ Ficha de **{character['name']}** salva"
                + (f" e postada em {channel.mention}." if posted
                   else ". Veja com `/rpg ficha ver`.")
                + "\nRole usando a ficha: `/rpg rolar investigação` "
                  "(o modificador vem da ficha)."),
            view=None)

    async def _resolve_table(self, interaction):
        table = await self.get_table_by_channel(interaction.channel_id)
        if table:
            return table
        return await self._active_table_of_user(
            interaction.guild_id, interaction.user.id)

    def _opening_text(self, table, players) -> str:
        info = VERSIONS[table["version"]]
        mentions = " ".join(f"<@{p['user_id']}>" for p in players)
        return (
            f"🕯️ **A história começa.** Mesa #{table['id']} — "
            f"{info['label']}, com {len(players)} jogadores: "
            f"{mentions}. Eu, Loki, serei o mestre.\n\n"
            f"**Regras rápidas:** declarem suas ações em texto livre; "
            f"quando houver risco, eu peço um teste e vocês rolam com "
            f"`/rpg rolar`. Ainda sem ficha? Cada um cria a sua com "
            f"`/rpg ficha criar` — nome, arquétipo/classe, atributos, "
            f"perícias e recursos. Sem ficha, sem protagonismo.\n\n"
            f"A narração completa entra na próxima etapa do protótipo — "
            f"por enquanto, a mesa está montada, privada e pronta "
            f"para a primeira cena.")

    async def _create_private_channel(self, guild, table_id, version,
                                      members):
        """Cria categoria (se faltar) e canal privado da mesa.

        Acesso: @everyone fora, só os membros da mesa + o bot.
        Levanta discord.Forbidden/HTTPException para quem chama
        desfazer o registro da mesa.
        """
        me = guild.me
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False),
            me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True,
                manage_channels=True, manage_messages=True),
        }
        for member in members:
            overwrites[member] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True)
        category = discord.utils.get(guild.categories, name="🎲 RPG")
        if category is None:
            category = await guild.create_category(
                "🎲 RPG",
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(
                        view_channel=False),
                    me: discord.PermissionOverwrite(
                        view_channel=True, manage_channels=True),
                },
                reason="Categoria das mesas de RPG do Loki")
        return await guild.create_text_channel(
            f"rpg-mesa-{table_id}",
            category=category,
            overwrites=overwrites,
            topic=f"Mesa de RPG #{table_id} — "
                  f"{VERSIONS[version]['label']} (Loki é o mestre)",
            reason="Canal privado da mesa de RPG")

    async def _channel_error_reply(self, interaction, table_id, error):
        await self.delete_table_record(table_id)
        if isinstance(error, discord.Forbidden):
            message = (
                "Não consegui criar o canal privado da mesa: falta "
                "permissão de **Gerenciar Canais** para o Loki (ou a "
                "categoria está restrita). A mesa não foi criada; "
                "libere a permissão e tente de novo.")
        else:
            logger.exception("Erro ao criar canal da mesa de RPG.")
            message = (
                "Deu erro ao criar o canal da mesa e nada foi criado. "
                "Tente de novo em instantes.")
        await interaction.response.send_message(message, ephemeral=True)

    def _no_permission_reply(self, interaction):
        return interaction.response.send_message(
            "Eu não tenho permissão de **Gerenciar Canais** neste "
            "servidor, então não consigo criar o canal privado da "
            "mesa. Peça a um administrador para liberar essa "
            "permissão para o Loki e tente de novo.",
            ephemeral=True)

    async def confirm_play(self, interaction, version, total_players,
                           selected):
        """Confirmação do /rpg jogar: mesa pronta, sem anúncio público."""
        guild = interaction.guild
        if not guild.me.guild_permissions.manage_channels:
            await self._no_permission_reply(interaction)
            return
        try:
            table_id = await self.create_table_with_players(
                guild.id, interaction.user.id, version, total_players,
                [(member.id, member.bot) for member in selected])
        except RpgError as error:
            await interaction.response.send_message(
                str(error), ephemeral=True)
            return
        members = [interaction.user, *selected]
        try:
            channel = await self._create_private_channel(
                guild, table_id, version, members)
        except (discord.Forbidden, discord.HTTPException) as error:
            await self._channel_error_reply(interaction, table_id, error)
            return
        await self.set_channel(table_id, channel.id)
        table = await self.get_table(table_id)
        players = await self.get_players(table_id)
        await channel.send(
            self._opening_text(table, players),
            embed=self._table_embed(table, players))
        await interaction.response.send_message(
            f"🎲 Mesa #{table_id} pronta e em andamento em "
            f"{channel.mention}, só para vocês. Boa história!",
            ephemeral=True)

    async def confirm_create(self, interaction, version, max_players):
        guild = interaction.guild
        if not guild.me.guild_permissions.manage_channels:
            await self._no_permission_reply(interaction)
            return
        try:
            table_id = await self.create_table_record(
                guild.id, interaction.user.id, version, max_players)
        except RpgError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        try:
            channel = await self._create_private_channel(
                guild, table_id, version, [interaction.user])
        except (discord.Forbidden, discord.HTTPException) as error:
            await self._channel_error_reply(interaction, table_id, error)
            return
        await self.set_channel(table_id, channel.id)
        table = await self.get_table(table_id)
        players = await self.get_players(table_id)
        await channel.send(
            f"🎲 **Mesa #{table_id} criada!** {interaction.user.mention} é o "
            f"anfitrião. Este canal é privado: só quem está na mesa vê.\n"
            f"Enquanto o lobby enche, cada um pode registrar o personagem "
            f"com `/rpg personagem`. Quando estiver todo mundo, o anfitrião "
            f"usa `/rpg iniciar`.",
            embed=self._table_embed(table, players))
        await interaction.response.send_message(
            f"Mesa #{table_id} criada em {channel.mention}. "
            f"Convide a galera pelo botão abaixo ou com "
            f"`/rpg entrar mesa:{table_id}`.",
            ephemeral=True)
        # Anúncio público com botão de entrada, no canal do menu.
        try:
            await interaction.channel.send(
                f"🎲 {interaction.user.mention} abriu uma mesa de "
                f"**{VERSIONS[version]['label']}** "
                f"(até {max_players} jogadores). Quem entrar ganha acesso "
                f"ao canal privado da mesa.",
                embed=self._table_embed(table, players),
                view=LobbyView(self, table_id))
        except discord.HTTPException:
            logger.warning("Não consegui anunciar o lobby da mesa %s.",
                           table_id)

    async def join_from_interaction(self, interaction, table_id):
        try:
            table = await self.join_table(
                interaction.guild_id, table_id, interaction.user.id)
        except RpgError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        channel = interaction.guild.get_channel(table["channel_id"])
        if channel is not None:
            try:
                await channel.set_permissions(
                    interaction.user, view_channel=True, send_messages=True,
                    reason="Entrou na mesa de RPG")
                await channel.send(
                    f"🚪 {interaction.user.mention} entrou na mesa!")
            except discord.HTTPException:
                logger.warning("Não consegui liberar o canal da mesa %s.",
                               table_id)
        players = await self.get_players(table_id)
        await interaction.response.send_message(
            f"Você entrou na mesa #{table_id} "
            f"({len(players)}/{table['max_players']}). "
            + (f"O jogo acontece em {channel.mention}." if channel else ""),
            ephemeral=True)

    @rpg_group.command(
        name="jogar",
        description="Monte a mesa numa tela só: RPG, quantos jogam e quem joga.")
    @app_commands.guild_only()
    async def jogar(self, interaction: discord.Interaction):
        view = PlayTableView(self, interaction.user.id)
        await interaction.response.send_message(
            view.summary(), view=view, ephemeral=True)

    @rpg_group.command(name="criar",
                       description="Abra uma mesa de RPG e escolha versão e vagas.")
    @app_commands.guild_only()
    async def criar(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            "🎲 **Nova mesa de RPG** — escolha a versão e quantos "
            "jogadores no máximo, depois confirme. Eu crio um canal "
            "privado só para quem estiver na mesa.",
            view=CreateTableView(self, interaction.user.id),
            ephemeral=True)

    @rpg_group.command(name="entrar",
                       description="Entre numa mesa de RPG em lobby.")
    @app_commands.describe(mesa="Número da mesa (veja no anúncio do lobby)")
    @app_commands.guild_only()
    async def entrar(self, interaction: discord.Interaction, mesa: int):
        await self.join_from_interaction(interaction, mesa)

    @rpg_group.command(name="sair",
                       description="Saia da mesa de RPG em lobby.")
    @app_commands.guild_only()
    async def sair(self, interaction: discord.Interaction):
        try:
            table = await self.leave_table(
                interaction.guild_id, interaction.user.id)
        except RpgError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        channel = interaction.guild.get_channel(table["channel_id"])
        if channel is not None:
            try:
                await channel.set_permissions(
                    interaction.user, overwrite=None,
                    reason="Saiu da mesa de RPG")
            except discord.HTTPException:
                logger.warning("Não consegui remover acesso da mesa %s.",
                               table["id"])
        await interaction.response.send_message(
            f"Você saiu da mesa #{table['id']} e perdeu o acesso ao "
            f"canal privado.", ephemeral=True)

    @rpg_group.command(name="iniciar",
                       description="Anfitrião: comece a história da mesa.")
    @app_commands.guild_only()
    async def iniciar(self, interaction: discord.Interaction):
        try:
            table, players = await self.start_table(
                interaction.guild_id, interaction.user.id)
        except RpgError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        channel = interaction.guild.get_channel(table["channel_id"])
        opening = self._opening_text(table, players)
        if channel is not None:
            try:
                await channel.send(opening,
                                   embed=self._table_embed(table, players))
            except discord.HTTPException:
                logger.warning("Não consegui postar a abertura da mesa %s.",
                               table["id"])
        await interaction.response.send_message(
            f"História iniciada na mesa #{table['id']}"
            + (f" em {channel.mention}." if channel else "."),
            ephemeral=True)

    @rpg_group.command(name="encerrar",
                       description="Anfitrião: encerre e arquive a mesa.")
    @app_commands.guild_only()
    async def encerrar(self, interaction: discord.Interaction):
        try:
            table = await self.close_table(
                interaction.guild_id, interaction.user.id)
        except RpgError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        channel = interaction.guild.get_channel(table["channel_id"])
        if channel is not None:
            try:
                await channel.edit(
                    name=f"arquivado-rpg-mesa-{table['id']}",
                    reason="Mesa de RPG encerrada e arquivada")
                for player in await self.get_players(table["id"]):
                    member = interaction.guild.get_member(player["user_id"])
                    if member is not None:
                        await channel.set_permissions(
                            member, view_channel=True, send_messages=False,
                            reason="Mesa arquivada: somente leitura")
                await channel.send(
                    "📦 **Mesa encerrada e arquivada.** O histórico fica "
                    "guardado aqui, em somente leitura. Obrigado por "
                    "jogar — o Caos agradece.")
            except discord.HTTPException:
                logger.warning("Não consegui arquivar o canal da mesa %s.",
                               table["id"])
        await interaction.response.send_message(
            f"Mesa #{table['id']} encerrada e arquivada. "
            f"O canal e o histórico foram mantidos.", ephemeral=True)

    @rpg_group.command(name="status",
                       description="Veja versão, estado, jogadores e vagas da mesa.")
    @app_commands.guild_only()
    async def status(self, interaction: discord.Interaction):
        table = await self._resolve_table(interaction)
        if not table:
            await interaction.response.send_message(
                "Você não está em nenhuma mesa ativa. "
                "Crie uma com `/rpg criar`.", ephemeral=True)
            return
        players = await self.get_players(table["id"])
        await interaction.response.send_message(
            embed=self._table_embed(table, players), ephemeral=True)

    @rpg_group.command(
        name="conta",
        description="Sua conta: patente, fragmentos, guilda e suas fichas.")
    @app_commands.guild_only()
    async def conta(self, interaction: discord.Interaction):
        account = await self.get_account(
            interaction.guild_id, interaction.user.id)
        embed = self._account_embed(account)
        if not account["characters"]:
            await interaction.response.send_message(
                embed=embed, ephemeral=True)
            return
        view = AccountView(
            self, interaction.guild_id, interaction.user.id, account)
        await interaction.response.send_message(
            embed=embed, view=view, ephemeral=True)

    @ficha_group.command(
        name="criar",
        description="Crie sua ficha de personagem num fluxo guiado.")
    @app_commands.guild_only()
    async def ficha_criar(self, interaction: discord.Interaction):
        table = await self._active_table_of_user(
            interaction.guild_id, interaction.user.id)
        if not table:
            await interaction.response.send_message(
                "Você não está em nenhuma mesa ativa. "
                "Comece com `/rpg jogar` e depois crie a ficha.",
                ephemeral=True)
            return
        existing = await self.get_character(
            table["id"], interaction.user.id)
        view = CharacterSheetView(
            self, interaction.user.id, table, existing)
        await interaction.response.send_message(
            view.summary(), view=view, ephemeral=True)

    @ficha_group.command(
        name="ver",
        description="Veja a sua ficha ou a de outro jogador da mesa.")
    @app_commands.describe(
        jogador="Jogador da mesa (vazio = você mesmo)")
    @app_commands.guild_only()
    async def ficha_ver(self, interaction: discord.Interaction,
                        jogador: discord.Member = None):
        table = await self._active_table_of_user(
            interaction.guild_id, interaction.user.id)
        if not table:
            await interaction.response.send_message(
                "Você não está em nenhuma mesa ativa.", ephemeral=True)
            return
        target = jogador or interaction.user
        players = await self.get_players(table["id"])
        if not any(p["user_id"] == target.id for p in players):
            await interaction.response.send_message(
                "Esse jogador não está na sua mesa.", ephemeral=True)
            return
        character = await self.get_character(table["id"], target.id)
        if not character:
            who = ("Você ainda não tem" if target.id == interaction.user.id
                   else f"{target.mention} ainda não tem")
            await interaction.response.send_message(
                f"{who} ficha nesta mesa. "
                f"Crie com `/rpg ficha criar`.", ephemeral=True)
            return
        conditions = await self.get_conditions(table["id"], target.id)
        inventory = await self.get_inventory(table["id"], target.id)
        equipment = await self.get_equipment(table["id"], target.id)
        await interaction.response.send_message(
            embed=self._character_embed(
                table, character, conditions, inventory, equipment),
            ephemeral=True)

    async def _target_character(self, interaction, jogador):
        """Mesa ativa + ficha do alvo, validando participação."""
        table = await self._active_table_of_user(
            interaction.guild_id, interaction.user.id)
        if not table:
            raise RpgError("Você não está em nenhuma mesa ativa.")
        target = jogador or interaction.user
        players = await self.get_players(table["id"])
        if not any(p["user_id"] == target.id for p in players):
            raise RpgError("Esse jogador não está na sua mesa.")
        character = await self.get_character(table["id"], target.id)
        if not character:
            who = ("Você ainda não tem"
                   if target.id == interaction.user.id
                   else f"{target.mention} ainda não tem")
            raise RpgError(
                f"{who} ficha nesta mesa. Crie com `/rpg ficha criar`.")
        return table, target, character

    @rpg_group.command(
        name="inventario",
        description="Veja os itens que o personagem carrega na jornada.")
    @app_commands.describe(
        jogador="Jogador da mesa (vazio = você mesmo)")
    @app_commands.guild_only()
    async def inventario(self, interaction: discord.Interaction,
                         jogador: discord.Member = None):
        try:
            table, target, character = await self._target_character(
                interaction, jogador)
        except RpgError as error:
            await interaction.response.send_message(
                str(error), ephemeral=True)
            return
        items = await self.get_inventory(table["id"], target.id)
        equipment = await self.get_equipment(table["id"], target.id)
        embed = discord.Embed(
            title=f"🎒 Inventário de {character['name']}",
            color=discord.Color.dark_purple())
        slot_lines = []
        for slot, label in EQUIPMENT_SLOTS.items():
            item = equipment.get(slot)
            if item:
                line = f"{label}: **{item['name']}**"
                if item.get("effect"):
                    line += f" ({item['effect']})"
            else:
                line = f"{label}: —"
            slot_lines.append(line)
        embed.add_field(name="⚔️ Equipamento",
                        value="\n".join(slot_lines), inline=False)
        if not items:
            embed.add_field(
                name="🎒 Mochila",
                value="Vazia por enquanto. O que a jornada entregar "
                      "aparece aqui.", inline=False)
        for item in items:
            value = ITEM_TYPES.get(item["item_type"], item["item_type"])
            if item.get("equip_slot"):
                slot = item["equip_slot"]
                value += (" • equipa em "
                          + EQUIPMENT_SLOTS.get(slot, "acessório"))
            if item.get("effect"):
                value += f" • {item['effect']}"
            if item["description"]:
                value += f" — {item['description']}"
            embed.add_field(
                name=f"{item['quantity']}× {item['name']}",
                value=value, inline=False)
        embed.set_footer(text=f"Mesa #{table['id']}")
        await interaction.response.send_message(
            embed=embed, ephemeral=True)

    @rpg_group.command(
        name="equipar",
        description="Equipe um item da mochila no slot dele.")
    @app_commands.describe(
        item="Nome do item na mochila",
        slot="Slot opcional (acessorio_1/acessorio_2 para acessórios)")
    @app_commands.guild_only()
    async def equipar(self, interaction: discord.Interaction,
                      item: app_commands.Range[str, 1, 80],
                      slot: str = None):
        try:
            equipped = await self.equipar_item(
                interaction.guild_id, interaction.user.id, item, slot)
        except RpgError as error:
            await interaction.response.send_message(
                str(error), ephemeral=True)
            return
        message = (
            f"⚔️ **{equipped['name']}** equipado em "
            f"{EQUIPMENT_SLOTS[equipped['equipped_slot']]}"
            + (f" ({equipped['effect']})" if equipped.get("effect")
               else "") + ".")
        if equipped.get("replaced"):
            message += (f" **{equipped['replaced']}** voltou "
                        "para a mochila.")
        await interaction.response.send_message(message, ephemeral=True)

    @rpg_group.command(
        name="desequipar",
        description="Tire o item de um slot e devolva à mochila.")
    @app_commands.describe(
        slot="arma_principal, arma_secundaria, armadura, "
             "acessorio_1 ou acessorio_2")
    @app_commands.guild_only()
    async def desequipar(self, interaction: discord.Interaction,
                         slot: str):
        try:
            removed = await self.desequipar_item(
                interaction.guild_id, interaction.user.id, slot)
        except RpgError as error:
            await interaction.response.send_message(
                str(error), ephemeral=True)
            return
        await interaction.response.send_message(
            f"🎒 **{removed['name']}** desequipado de "
            f"{EQUIPMENT_SLOTS[removed['slot']]} e guardado "
            "na mochila.", ephemeral=True)

    @rpg_group.command(
        name="jornada",
        description="Histórico e progresso do personagem na jornada.")
    @app_commands.describe(
        jogador="Jogador da mesa (vazio = você mesmo)")
    @app_commands.guild_only()
    async def jornada(self, interaction: discord.Interaction,
                      jogador: discord.Member = None):
        try:
            table, target, character = await self._target_character(
                interaction, jogador)
        except RpgError as error:
            await interaction.response.send_message(
                str(error), ephemeral=True)
            return
        events = await self.get_journey(table["id"], target.id, limit=15)
        level, current, needed = xp_progress(character.get("xp") or 0)
        embed = discord.Embed(
            title=f"📖 Jornada de {character['name']}",
            description=(
                f"⭐ Nível {level} • {current}/{needed} XP para o "
                f"próximo (total {character.get('xp') or 0})"),
            color=discord.Color.dark_purple())
        if not events:
            embed.add_field(
                name="Histórico", value="Nada registrado ainda.",
                inline=False)
        for event in events:
            label = EVENT_LABELS.get(event["event_type"],
                                     event["event_type"])
            embed.add_field(
                name=label, value=event["description"], inline=False)
        embed.set_footer(
            text=f"Mesa #{table['id']} • últimos {len(events)} registros")
        await interaction.response.send_message(
            embed=embed, ephemeral=True)

    @rpg_group.command(
        name="dar",
        description="Anfitrião: entregue um item a um jogador da mesa.")
    @app_commands.describe(
        jogador="Jogador que recebe o item",
        item="Nome do item",
        quantidade="Quantidade (padrão 1)",
        tipo="comum, magico, pista ou documento",
        descricao="Descrição curta do item",
        slot="Slot onde equipa: arma_principal, arma_secundaria, "
             "armadura ou acessorio (vazio = só mochila)",
        efeito="Efeito simples, ex.: +1 de defesa")
    @app_commands.guild_only()
    async def dar(self, interaction: discord.Interaction,
                  jogador: discord.Member,
                  item: app_commands.Range[str, 1, 80],
                  quantidade: app_commands.Range[int, 1, 99] = 1,
                  tipo: str = "comum",
                  descricao: app_commands.Range[str, 0, 300] = "",
                  slot: str = None,
                  efeito: app_commands.Range[str, 0, 120] = ""):
        table = await self._active_table_of_user(
            interaction.guild_id, interaction.user.id)
        if not table:
            await interaction.response.send_message(
                "Você não está em nenhuma mesa ativa.", ephemeral=True)
            return
        if table["host_id"] != interaction.user.id:
            await interaction.response.send_message(
                "Só o anfitrião da mesa entrega itens com /rpg dar.",
                ephemeral=True)
            return
        players = await self.get_players(table["id"])
        if not any(p["user_id"] == jogador.id for p in players):
            await interaction.response.send_message(
                "Esse jogador não está na sua mesa.", ephemeral=True)
            return
        try:
            gained = await self._ganhar_item_table(
                table["id"], jogador.id, item, quantidade, tipo,
                descricao, origin="mestre", slot=slot, effect=efeito)
        except RpgError as error:
            await interaction.response.send_message(
                str(error), ephemeral=True)
            return
        channel = interaction.guild.get_channel(table["channel_id"])
        if channel is not None:
            try:
                await channel.send(
                    f"🎒 {jogador.mention} recebeu "
                    f"**{quantidade}× {gained['name']}** "
                    f"({ITEM_TYPES[gained['item_type']].lower()}).")
            except discord.HTTPException:
                logger.warning(
                    "Não consegui anunciar item entregue na mesa %s.",
                    table["id"])
        await interaction.response.send_message(
            f"Item entregue: {quantidade}× {gained['name']} para "
            f"{jogador.mention} (mochila agora com "
            f"{gained['quantity']}).", ephemeral=True)

    @rpg_group.command(
        name="personagem",
        description="Atalho rápido: registre nome e conceito (ficha "
                    "completa é /rpg ficha criar).")
    @app_commands.describe(nome="Nome do personagem",
                           conceito="Conceito em poucas palavras")
    @app_commands.guild_only()
    async def personagem(self, interaction: discord.Interaction,
                         nome: app_commands.Range[str, 1, 40],
                         conceito: app_commands.Range[str, 1, 120]):
        try:
            table = await self.set_character(
                interaction.guild_id, interaction.user.id, nome, conceito)
        except RpgError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await interaction.response.send_message(
            f"🎭 Personagem registrado na mesa #{table['id']}: "
            f"**{nome.strip()}** — {conceito.strip()}.\n"
            f"Para a ficha completa (atributos, perícias e recursos), "
            f"use `/rpg ficha criar`.",
            ephemeral=True)

    @rpg_group.command(
        name="rolar",
        description="Role 1d20 usando a ficha (ou modificador manual).")
    @app_commands.describe(
        atributo="Perícia/atributo da ficha (ex.: investigação) ou "
                 "qualquer teste",
        modificador="Modificador manual, se não usar a ficha")
    @app_commands.guild_only()
    async def rolar(self, interaction: discord.Interaction,
                    atributo: app_commands.Range[str, 1, 40],
                    modificador: app_commands.Range[int, -10, 10] = None):
        table = await self.get_table_by_channel(interaction.channel_id)
        if not table:
            await interaction.response.send_message(
                "Dados só rolam dentro do canal privado da mesa.",
                ephemeral=True)
            return
        players = await self.get_players(table["id"])
        player = next((p for p in players
                       if p["user_id"] == interaction.user.id), None)
        if player is None:
            await interaction.response.send_message(
                "Só participantes da mesa rolam dados aqui.", ephemeral=True)
            return
        # Ficha manda: se o termo bate com atributo/perícia e nenhum
        # modificador manual foi passado, o número vem da ficha.
        character = await self.get_character(
            table["id"], interaction.user.id)
        from_sheet = (sheet_modifier(character, atributo)
                      if modificador is None else None)
        if from_sheet is not None:
            modifier, breakdown = from_sheet
            account = f"({breakdown})"
        else:
            modifier = modificador or 0
            account = "(modificador manual)"
        result = roll_d20(modifier)
        sign = f"+{modifier}" if modifier >= 0 else str(modifier)
        who = ((character or {}).get("name")
               or player["character_name"]
               or interaction.user.display_name)
        emoji = {"crítico natural": "🌟", "desastre natural": "💀"}.get(
            result["reading"], "🎲")
        await interaction.response.send_message(
            f"{emoji} **{who}** testa **{atributo.strip()}** {account}: "
            f"d20 = **{result['die']}** {sign} = **{result['total']}** "
            f"— {result['reading']}.")


async def setup(bot: commands.Bot):
    await bot.add_cog(RpgManager(bot))
