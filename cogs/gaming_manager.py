from __future__ import annotations

import random
from datetime import datetime
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands


# Textos leves e fictícios para manter as brincadeiras dentro do clima do servidor.
CULPADO_SITUACOES = [
    "por fazer a equipe perder uma partida que nem tinha começado.",
    "por gastar toda a sorte do servidor e ainda reclamar do azar.",
    "por perguntar 'quem vai jogar?' e desaparecer em seguida.",
    "por transformar uma vitória fácil em um evento histórico de sofrimento.",
    "por dizer 'última partida' e iniciar mais cinco.",
    "por culpar o lag mesmo estando parado.",
    "por escolher o pior caminho possível e chamar isso de estratégia.",
    "por estar envolvido em 87% das decisões questionáveis do grupo.",
    "por esquecer o objetivo principal e sair explorando o mapa.",
    "por trazer azar até para quem está assistindo.",
]

PREVISOES = [
    "Hoje você vai errar um tiro parado e culpar o ping.",
    "Uma grande vitória se aproxima. Infelizmente, não será sua.",
    "Cuidado com aquele amigo que diz 'confia'. Ele não sabe o que está fazendo.",
    "Os astros indicam que você vai abrir o jogo, atualizar o jogo e não jogar.",
    "Hoje sua mira estará calibrada. O problema será encontrar o inimigo.",
    "Uma mensagem inesperada chegará: 'bora jogar?'. Você responderá depois de três horas.",
    "Seu destino está ligado a uma queda inexplicável em um lugar completamente seguro.",
    "Você terá sorte no amor e azar no matchmaking. Não dá para ganhar tudo.",
    "Alguém vai pedir para você carregar. Os astros recomendam fingir que a internet caiu.",
    "Uma sequência de derrotas está no horizonte. Mas pelo menos o lobby estará animado.",
    "Hoje é um ótimo dia para testar uma estratégia nova. Não é um ótimo dia para vencer.",
    "Você encontrará um item lendário e morrerá antes de conseguir usar.",
]

PROCURADO_CRIMES = [
    "Abandonar a equipe no momento mais importante.",
    "Prometer que ia carregar e terminar no último lugar.",
    "Roubar loot de um companheiro e fingir que não viu.",
    "Dizer 'só mais uma' e prender todo mundo por mais duas horas.",
    "Errar um alvo parado e culpar o teclado.",
    "Começar uma missão sem avisar o restante do grupo.",
    "Usar a última poção sem consultar a equipe.",
    "Ficar AFK bem na hora em que todo mundo precisava.",
    "Falar 'estou chegando' enquanto ainda está no menu.",
    "Causar um desastre e perguntar quem foi.",
]

JULGAMENTO_ACUSACOES = [
    "Ser culpado por sumir quando chega a hora de fechar o grupo.",
    "Usar a frase 'confia em mim' antes de uma decisão desastrosa.",
    "Acumular recursos durante a partida e esquecer de usar todos.",
    "Afirmar que o jogo está fácil depois de ser carregado pela equipe.",
    "Iniciar uma votação e votar contra a própria sugestão.",
    "Fazer a equipe esperar enquanto configura os gráficos.",
    "Escolher sempre o personagem mais difícil e culpar o balanceamento.",
    "Dizer que está sem áudio depois de não ouvir absolutamente nada.",
]

JULGAMENTO_PROVAS = [
    "Uma testemunha afirma ter ouvido a frase: 'foi sem querer'.",
    "Foram encontradas três desculpas diferentes em menos de cinco minutos.",
    "O histórico de partidas se recusou a defender o acusado.",
    "Uma captura de tela mostra o acusado tomando a decisão questionável.",
    "O grupo inteiro ficou em silêncio quando o nome do acusado foi mencionado.",
    "O acusado respondeu 'kkkk' e se recusou a apresentar defesa.",
    "Os registros do servidor apontam uma quantidade suspeita de azar ao redor do acusado.",
]

JULGAMENTO_SENTENCAS = [
    "Condenado a escolher o próximo jogo da galera.",
    "Condenado a passar uma partida inteira sem reclamar.",
    "Condenado a entregar o próximo loot raro para outra pessoa.",
    "Condenado a jogar a próxima partida com a responsabilidade de dar call.",
    "Condenado a admitir que o problema talvez não fosse o ping.",
    "Condenado a ficar responsável por chamar todo mundo para a próxima sessão.",
    "Condenado a ouvir 'eu avisei' durante as próximas 24 horas.",
    "Condenado a pagar uma rodada de elogios sinceros para a equipe.",
]

RECOMPENSAS = [
    "R$ 3,50 e um salgado frio",
    "1.000 moedas imaginárias",
    "um pacote de biscoito aberto",
    "uma skin que ninguém pediu",
    "o respeito temporário do servidor",
    "um abraço e uma cobrança pendente",
    "50 pontos de honra duvidosa",
    "um cargo chamado 'Suspeito(a)' por 24 horas",
]


class GamingManager(commands.Cog):
    """Comandos de brincadeira e interação para a comunidade."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @staticmethod
    def _get_random_member(guild: discord.Guild) -> discord.Member | None:
        members = [member for member in guild.members if not member.bot]
        return random.choice(members) if members else None

    @app_commands.command(
        name="culpado",
        description="Descubra quem será o culpado oficial de hoje.",
    )
    async def culpado(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Esse comando só funciona dentro de um servidor.",
                ephemeral=True,
            )
            return

        member = self._get_random_member(interaction.guild)
        if member is None:
            await interaction.response.send_message(
                "Não encontrei membros disponíveis para assumir essa culpa.",
                ephemeral=True,
            )
            return

        situation = random.choice(CULPADO_SITUACOES)
        embed = discord.Embed(
            title="🔎 Investigação concluída",
            description=(
                f"Após uma análise extremamente questionável, chegamos a um veredito:\n\n"
                f"**{member.mention}** é o(a) culpado(a) oficial!\n"
                f"Acusação: {situation}"
            ),
            color=discord.Color.orange(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="O resultado é aleatório. A defesa foi ignorada por motivos cômicos.")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name="previsao",
        description="Consulte sua previsão gamer para hoje.",
    )
    async def previsao(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Esse comando só funciona dentro de um servidor.",
                ephemeral=True,
            )
            return

        today = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
        seed = f"{interaction.guild.id}:{interaction.user.id}:{today}"
        daily_random = random.Random(seed)
        prediction = daily_random.choice(PREVISOES)

        embed = discord.Embed(
            title="🔮 Previsão gamer do dia",
            description=(
                f"**Consulente:** {interaction.user.mention}\n\n"
                f"{prediction}"
            ),
            color=discord.Color.purple(),
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.set_footer(text=f"Previsão de {today} • Os astros não aceitam reclamações.")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name="procurado",
        description="Crie um cartaz de procurado para alguém do servidor.",
    )
    @app_commands.describe(membro="Quem será procurado?")
    async def procurado(
        self,
        interaction: discord.Interaction,
        membro: discord.Member,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Esse comando só funciona dentro de um servidor.",
                ephemeral=True,
            )
            return

        crime = random.choice(PROCURADO_CRIMES)
        reward = random.choice(RECOMPENSAS)

        embed = discord.Embed(
            title="🤠 PROCURADO(A)",
            description=(
                f"## {discord.utils.escape_markdown(membro.display_name)}\n"
                f"**ACUSAÇÃO:** {crime}\n\n"
                f"**RECOMPENSA:** {reward}"
            ),
            color=discord.Color.dark_red(),
        )
        embed.set_image(url=membro.display_avatar.url)
        embed.add_field(
            name="Nível de periculosidade",
            value=random.choice(["Duvidoso", "Altamente suspeito", "Perigo para o próprio time", "Sem salvação"]),
            inline=True,
        )
        embed.add_field(
            name="Status",
            value="Foragido(a) do bom senso",
            inline=True,
        )
        embed.set_footer(text="Cartaz fictício • Não oferecemos recompensa de verdade.")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(
        name="julgamento",
        description="Leve alguém a julgamento por um crime gamer absurdo.",
    )
    @app_commands.describe(acusado="Quem vai sentar no banco dos réus?")
    async def julgamento(
        self,
        interaction: discord.Interaction,
        acusado: discord.Member,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "Esse comando só funciona dentro de um servidor.",
                ephemeral=True,
            )
            return

        accusation = random.choice(JULGAMENTO_ACUSACOES)
        evidence = random.choice(JULGAMENTO_PROVAS)
        sentence = random.choice(JULGAMENTO_SENTENCAS)

        embed = discord.Embed(
            title="⚖️ Tribunal Supremo do Discord",
            description=(
                f"**Réu:** {acusado.mention}\n"
                f"**Juiz:** {interaction.user.mention}\n\n"
                f"**Acusação**\n{accusation}\n\n"
                f"**Prova apresentada**\n{evidence}\n\n"
                f"**Sentença**\n{sentence}"
            ),
            color=discord.Color.gold(),
        )
        embed.set_thumbnail(url=acusado.display_avatar.url)
        embed.set_footer(text="Julgamento 100% fictício • Direito de defesa: infelizmente indisponível.")
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(GamingManager(bot))
