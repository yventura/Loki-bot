import discord
from discord import app_commands
from discord.ext import commands


GITHUB_URL = "https://github.com/yventura/Loki-bot"
FOOTER = "Loki Bot • Ventura Dev"


class AjudaSelect(discord.ui.Select):
    def __init__(self, view: "AjudaView") -> None:
        self.ajuda_view = view

        options = [
            discord.SelectOption(
                label=category,
                description=data["description"][:100],
                emoji=data.get("emoji"),
                value=category,
            )
            for category, data in view.categories.items()
            if category != view.current_category
        ]

        super().__init__(
            placeholder="Selecione uma categoria...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.ajuda_view.show_category(interaction, self.values[0])


class AjudaView(discord.ui.View):
    """Painel interativo único de ajuda do Loki Bot."""

    def __init__(self, author: discord.User | discord.Member) -> None:
        super().__init__(timeout=180)

        self.author = author
        self.current_category = None

        self.categories = {
            "Diversão e Jogos": {
                "emoji": "🎮",
                "description": "Comandos de diversão, jogos e entretenimento.",
                "commands": [
                    ("`/culpado`", "Descubra quem será o culpado da vez."),
                    ("`/previsao`", "Consulte uma previsão aleatória."),
                    ("`/procurado`", "Crie um cartaz de procurado."),
                    ("`/julgamento`", "Coloque alguém no tribunal do caos."),
                    ("`/gartic start`", "Inicie uma partida de Gartic."),
                    ("`/gartic pause`", "Pause ou retome a partida."),
                    ("`/gartic skip`", "Pule a rodada atual."),
                    ("`/gartic dica`", "Solicite uma dica da palavra."),
                    ("`/gartic imagem`", "Cadastre uma imagem para o jogo."),
                    ("`/gartic encerrar`", "Encerre a partida atual."),
                ],
            },
            "Jornada do Caos": {
                "emoji": "⚔️",
                "description": "Acompanhe sua evolução e suas atividades.",
                "commands": [
                    ("`/perfil`", "Consulte seu perfil e progresso."),
                    ("`/ranking`", "Veja o ranking de jogadores."),
                    ("`/quest diaria`", "Consulte as missões diárias."),
                    ("`/quest semanal`", "Consulte as missões semanais."),
                    ("`/quest resgatar`", "Resgate suas recompensas."),
                    ("`/quest historico`", "Consulte seu histórico de missões."),
                    ("`/quest ranking`", "Veja o ranking de missões."),
                ],
            },
            "Economia e Guildas": {
                "emoji": "💰",
                "description": "Gerencie seus recursos e sua guilda.",
                "commands": [
                    ("`/carteira`", "Consulte seu saldo de Fragmentos."),
                    ("`/guilda fundar`", "Inicie a fundação de uma guilda."),
                    ("`/guilda convites`", "Veja seus convites pendentes."),
                    ("`/guilda aceitar`", "Aceite um convite de guilda."),
                    ("`/guilda perfil`", "Consulte os dados da sua guilda."),
                    ("`/guilda membros`", "Veja os integrantes da sua guilda."),
                    ("`/guilda contribuir`", "Deposite Fragmentos no tesouro."),
                    ("`/guilda sair`", "Saia da sua guilda atual."),
                ],
            },
            "RPG": {
                "emoji": "🎲",
                "description": "RPG em grupo com o Loki como mestre.",
                "commands": [
                    ("`/rpg jogar`", "⭐ Comece aqui: escolha o RPG, quantos jogam e quem joga, numa tela só."),
                    ("`/rpg criar`", "Alternativa: abra um lobby público e escolha versão e vagas."),
                    ("`/rpg entrar`", "Entre numa mesa em lobby."),
                    ("`/rpg sair`", "Saia da mesa em lobby."),
                    ("`/rpg iniciar`", "Anfitrião: comece a história."),
                    ("`/rpg encerrar`", "Anfitrião: encerre e arquive a mesa."),
                    ("`/rpg status`", "Veja jogadores, vagas e estado da mesa."),
                    ("`/rpg conta`", "👤 Sua conta: patente, fragmentos, guilda e suas fichas (nome, raça e nível), com detalhe ao selecionar."),
                    ("`/rpg ficha criar`", "🎭 Crie sua ficha guiada: raça, arquétipo/classe, atributos, perícias e recursos."),
                    ("`/rpg ficha ver`", "Veja a sua ficha ou a de outro jogador da mesa."),
                    ("`/rpg inventario`", "🎒 Equipamento por slot e itens da mochila."),
                    ("`/rpg equipar` / `/rpg desequipar`", "Equipe ou guarde um item do inventário."),
                    ("`/rpg jornada`", "📖 Histórico, XP e nível do personagem na jornada."),
                    ("`/rpg dar`", "Anfitrião: entregue um item a um jogador da mesa."),
                    ("`/rpg personagem`", "Atalho rápido: só nome e conceito."),
                    ("`/rpg rolar`", "Role 1d20 usando a ficha (ex.: investigação) no canal da mesa."),
                ],
            },
            "Música": {
                "emoji": "🎵",
                "description": "Reproduza e controle músicas no servidor.",
                "commands": [
                    ("`/play`", "Reproduza uma música ou playlist."),
                    ("`/skip`", "Pule a música atual."),
                    ("`/pause`", "Pause ou retome a reprodução."),
                    ("`/stop`", "Encerre a reprodução."),
                ],
            },
            "Lives e Streamers": {
                "emoji": "📺",
                "description": "Acompanhe transmissões e streamers.",
                "commands": [
                    ("`/live adicionar`", "Adicione um streamer ao monitoramento."),
                    ("`/live remover`", "Remova um streamer monitorado."),
                    ("`/live listar`", "Consulte os streamers monitorados."),
                    ("`/live verificar`", "Veja se um streamer está ao vivo."),
                    ("`/live status`", "Verifique o estado do monitoramento."),
                ],
            },
            "Comunidade": {
                "emoji": "🌐",
                "description": "Ferramentas de interação com a comunidade.",
                "commands": [
                    ("`/ajuda`", "Abre este painel de ajuda."),
                    ("`/ping`", "Verifica se o Loki Bot está respondendo."),
                ],
            },
            "Administração": {
                "emoji": "🛠️",
                "description": "Ferramentas administrativas do servidor.",
                "commands": [
                    ("`/xp_canal`", "Configure os canais de recebimento de XP."),
                    ("`/live configurar`", "Defina canal e cargo dos alertas de live."),
                    ("`/live testar`", "Envie uma notificação de live de teste."),
                    ("`/sala configurar`", "Defina o canal que cria salas temporárias."),
                    ("`/sala status`", "Consulte as salas temporárias."),
                    ("`/boasvindas configurar`", "Defina o canal de boas-vindas."),
                    ("`/boasvindas despedida`", "Defina o canal de despedidas."),
                    ("`/boasvindas mensagem`", "Personalize a boas-vindas."),
                    ("`/boasvindas mensagem_saida`", "Personalize a despedida."),
                    ("`/boasvindas cargo`", "Defina o cargo automático."),
                    ("`/boasvindas status`", "Exiba as configurações."),
                    ("`/boasvindas testar`", "Visualize a mensagem de boas-vindas."),
                    ("`/boasvindas remover_cargo`", "Desative o cargo automático."),
                    ("`/boasvindas remover_configuracao`", "Desative boas-vindas e despedidas."),
                ],
            },
            "Sobre o Loki Bot": {
                "emoji": "🌀",
                "description": "Conheça o Agente do Caos.",
                "commands": [
                    ("**Loki Bot | O Agente do Caos**", "A ordem é opcional. O caos é obrigatório."),
                    ("**Desenvolvimento**", "Python, Discord.py e SQLite, por Ventura Dev."),
                    ("**Código-fonte**", f"[Repositório no GitHub]({GITHUB_URL})"),
                ],
            },
        }

        self.build_components()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(
                "Este painel pertence a quem executou o comando.",
                ephemeral=True,
            )
            return False

        return True

    def build_components(self) -> None:
        self.clear_items()
        self.add_item(AjudaSelect(self))

        if self.current_category is not None:
            home_button = discord.ui.Button(
                label="Início",
                emoji="🏠",
                style=discord.ButtonStyle.secondary,
            )
            home_button.callback = self.home_callback
            self.add_item(home_button)

        repository_button = discord.ui.Button(
            label="Repositório",
            emoji="📂",
            style=discord.ButtonStyle.link,
            url=GITHUB_URL,
        )
        self.add_item(repository_button)

        close_button = discord.ui.Button(
            label="Fechar",
            emoji="✖️",
            style=discord.ButtonStyle.danger,
        )
        close_button.callback = self.close_callback
        self.add_item(close_button)

    def build_home_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="🌀 Central de Ajuda do Loki Bot",
            description=(
                "Bem-vindo ao **Loki Bot | O Agente do Caos**.\n\n"
                "Aqui você encontra os comandos e recursos disponíveis "
                "no servidor.\n\n"
                "**Selecione uma categoria no menu abaixo para consultar "
                "seus comandos e funcionalidades.**"
            ),
            color=discord.Color.dark_purple(),
        )

        for category, data in self.categories.items():
            embed.add_field(
                name=f"{data['emoji']} {category}",
                value=data["description"],
                inline=True,
            )

        embed.set_footer(text=FOOTER)
        return embed

    def build_category_embed(self, category: str) -> discord.Embed:
        data = self.categories[category]

        embed = discord.Embed(
            title=f"{data['emoji']} {category}",
            description=data["description"],
            color=discord.Color.dark_purple(),
        )

        command_text = "\n".join(
            f"{command} — {description}"
            for command, description in data["commands"]
        )

        embed.add_field(
            name="Comandos e funcionalidades",
            value=command_text or "Nenhum comando disponível.",
            inline=False,
        )

        embed.set_footer(text=FOOTER)
        return embed

    async def show_category(
        self, interaction: discord.Interaction, category: str
    ) -> None:
        self.current_category = category
        self.build_components()

        await interaction.response.edit_message(
            embed=self.build_category_embed(category),
            view=self,
        )

    async def home_callback(self, interaction: discord.Interaction) -> None:
        self.current_category = None
        self.build_components()

        await interaction.response.edit_message(
            embed=self.build_home_embed(),
            view=self,
        )

    async def close_callback(self, interaction: discord.Interaction) -> None:
        for item in self.children:
            item.disabled = True

        await interaction.response.edit_message(
            content="Painel de ajuda fechado.",
            embed=None,
            view=self,
        )

        self.stop()


class General(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="ping",
        description="Verifica se o Loki Bot está respondendo.",
    )
    async def ping(self, interaction: discord.Interaction) -> None:
        latency_ms = round(self.bot.latency * 1000)
        await interaction.response.send_message(
            f"🏓 Pong! Latência: **{latency_ms} ms**", ephemeral=True
        )

    @app_commands.command(
        name="ajuda",
        description="Mostra os comandos e funcionalidades do Loki Bot.",
    )
    async def ajuda(self, interaction: discord.Interaction) -> None:
        view = AjudaView(interaction.user)
        await interaction.response.send_message(
            embed=view.build_home_embed(),
            view=view,
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(General(bot))
