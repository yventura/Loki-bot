import discord
from discord import app_commands
from discord.ext import commands


class General(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="ping", description="Verifica se o Ventura Bot está respondendo.")
    async def ping(self, interaction: discord.Interaction) -> None:
        latency_ms = round(self.bot.latency * 1000)
        await interaction.response.send_message(
            f"🏓 Pong! Latência: **{latency_ms} ms**", ephemeral=True
        )

    @app_commands.command(name="ajuda", description="Mostra os módulos do Loki Bot.")
    async def ajuda(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            title="Loki Bot",
            description="Seu assistente para lives, jogos e comunidade.",
            color=discord.Color.blurple(),
        )
        embed.add_field(name="📡 LIVE Manager", value="Monitoramento e alertas de transmissões.", inline=False)
        embed.add_field(name="🎵 Music Player", value="Reprodução e controles em canais de voz.", inline=False)
        embed.add_field(name="🎮 Gaming Manager", value="Sorteios, equipes e cargos por jogo.", inline=False)
        embed.add_field(name="🏘️ Community Manager", value="Boas-vindas, XP, cargos e salas temporárias.", inline=False)
        embed.add_field(name="🧠 Quiz & Challenges", value="Quizzes, desafios e pontuação.", inline=False)
        embed.add_field(name="🛡️ Moderação", value="Ferramentas de proteção e registros.", inline=False)
        embed.set_footer(text="Loki Bot • Em desenvolvimento")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(General(bot))
