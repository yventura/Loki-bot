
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
                "Confira abaixo os comandos disponíveis no Server do Caos."
            ),
            color=discord.Color.dark_purple()
        )

        embed.add_field(
            name="🎵 Música",
            value=(
                "`/play` - Pesquisa ou reproduz músicas e playlists.\n"
                "`/skip` - Pula a música atual.\n"
                "`/pause` - Pausa ou retoma a reprodução.\n"
                "`/stop` - Encerra a reprodução e limpa a fila."
            ),
            inline=False
        )

        embed.add_field(
            name="📡 Transmissões (LIVE)",
            value=(
                "`/live adicionar` - Cadastra um streamer.\n"
                "`/live remover` - Remove um streamer.\n"
                "`/live listar` - Lista os streamers cadastrados.\n"
                "`/live configurar` - Configura canal e cargo de notificação.\n"
                "`/live testar` - Envia uma notificação de teste.\n"
                "`/live verificar` - Verifica o status de um streamer.\n"
                "`/live status` - Consulta a configuração do monitoramento."
            ),
            inline=False
        )

        embed.add_field(
            name="🎮 Diversão",
            value=(
                "`/culpado` - Descobre quem é o culpado do momento.\n"
                "`/previsao` - Recebe sua previsão gamer do dia.\n"
                "`/procurado` - Cria um cartaz de procurado.\n"
                "`/julgamento` - Julga alguém por crimes absurdos."
            ),
            inline=False
        )

        embed.add_field(
            name="👥 Comunidade",
            value=(
                "Recursos de XP, níveis, cargos e salas temporárias "
                "serão apresentados conforme forem disponibilizados."
            ),
            inline=False
        )

        embed.add_field(
            name="🧠 Quiz e Desafios",
            value=(
                "Quizzes, desafios e rankings serão apresentados "
                "conforme forem disponibilizados."
            ),
            inline=False
        )

        embed.add_field(
            name="🛡️ Moderação",
            value=(
                "Ferramentas de moderação serão apresentadas "
                "conforme forem disponibilizadas."
            ),
            inline=False
        )

        embed.set_footer(
            text="LOKI • Bot oficial do Caos"
        )

        await interaction.response.send_message(embed=embed)


async def setup(bot):
    await bot.add_cog(Informacao(bot))
