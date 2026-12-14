
import discord
from discord import app_commands
from discord.ext import commands


class Informacao(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="informacao",
        description="Exibe os comandos e funcionalidades do LOKI."
    )
    async def informacao(self, interaction: discord.Interaction):

        embed = discord.Embed(
            title="🔮 LOKI | Central de Informações",
            description=(
                "A ordem é opcional. O caos é obrigatório.\n\n"
                "Conheça os recursos disponíveis no Server do Caos "
                "e descubra como participar dessa bagunça organizada."
            ),
            color=discord.Color.dark_purple()
        )

        # MÚSICA
        embed.add_field(
            name="🎵 Música",
            value=(
                "`/play` - Pesquisa e reproduz músicas ou playlists.\n"
                "`/skip` - Pula a música atual.\n"
                "`/pause` - Pausa ou retoma a reprodução.\n"
                "`/stop` - Encerra a reprodução e limpa a fila."
            ),
            inline=False
        )

        # TRANSMISSÕES
        embed.add_field(
            name="📡 Transmissões (LIVE)",
            value=(
                "`/live adicionar` - Cadastra um streamer.\n"
                "`/live remover` - Remove um streamer monitorado.\n"
                "`/live listar` - Lista os streamers cadastrados.\n"
                "`/live configurar` - Configura canal e cargo de notificação.\n"
                "`/live testar` - Envia uma notificação de teste.\n"
                "`/live verificar` - Verifica o status de um streamer.\n"
                "`/live status` - Consulta a configuração do monitoramento."
            ),
            inline=False
        )

        # DIVERSÃO
        embed.add_field(
            name="🎮 Diversão e Caos",
            value=(
                "`/culpado` - Descobre quem é o culpado do momento.\n"
                "`/previsao` - Recebe sua previsão gamer do dia.\n"
                "`/procurado` - Cria um cartaz de procurado.\n"
                "`/julgamento` - Julga alguém por crimes absurdos."
            ),
            inline=False
        )

        # JORNADA DO CAOS
        embed.add_field(
            name="⚔️ Jornada do Caos",
            value=(
                "`/perfil` - Consulta seu nível, patente, XP e carteira.\n"
                "`/perfil membro` - Consulta o progresso de outro jogador.\n"
                "`/ranking` - Exibe os maiores níveis do servidor.\n"
                "`/xp_canal` - Ativa ou desativa o ganho de XP em um canal.\n\n"
                "**Como funciona?**\n"
                "Participe das conversas e acumule XP para subir de nível "
                "e conquistar novas patentes.\n"
                "Mensagens válidas concedem entre 15 e 25 XP, respeitando "
                "o tempo de espera e o limite diário."
            ),
            inline=False
        )

        # ECONOMIA
        embed.add_field(
            name="💠 Economia | Fragmentos do Caos",
            value=(
                "`/carteira` - Consulta seu saldo de Fragmentos do Caos.\n"
                "`/carteira membro` - Consulta a carteira de outro jogador.\n\n"
                "Os Fragmentos são a moeda do servidor e podem ser "
                "utilizados nos sistemas de Guildas do Caos."
            ),
            inline=False
        )

        # GUILDAS
        embed.add_field(
            name="🏛️ Guildas do Caos",
            value=(
                "`/guilda fundar` - Inicia a fundação de uma guilda.\n"
                "`/guilda convites` - Consulta convites de fundação pendentes.\n"
                "`/guilda aceitar` - Aceita um convite pelo comando.\n"
                "`/guilda perfil` - Consulta os dados da sua guilda.\n"
                "`/guilda membros` - Lista os integrantes da guilda.\n"
                "`/guilda contribuir` - Deposita Fragmentos no tesouro coletivo.\n"
                "`/guilda sair` - Sai da guilda atual.\n\n"
                "**Requisitos para fundar:**\n"
                "• Nível mínimo 15 para o fundador.\n"
                "• 500 Fragmentos do Caos.\n"
                "• Três integrantes, incluindo o fundador.\n"
                "• Os dois convidados precisam aceitar em até 24 horas.\n\n"
                "Os convites podem ser aceitos ou recusados pelos botões "
                "enviados pelo LOKI nas mensagens privadas."
            ),
            inline=False
        )

        # STATUS DO PROJETO
        embed.add_field(
            name="🚧 Em desenvolvimento",
            value=(
                "Novos sistemas e funcionalidades estão sendo preparados "
                "para ampliar a experiência do Server do Caos.\n\n"
                "Quiz, desafios avançados e ferramentas adicionais de "
                "moderação ainda não fazem parte desta central."
            ),
            inline=False
        )

        embed.set_footer(
            text="LOKI • Bot oficial do Server do Caos"
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )


async def setup(bot):
    await bot.add_cog(Informacao(bot))
