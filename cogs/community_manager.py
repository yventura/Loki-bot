from discord.ext import commands


class CommunityManager(commands.Cog):
    """Boas-vindas, cargos automáticos, XP e salas temporárias."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CommunityManager(bot))
