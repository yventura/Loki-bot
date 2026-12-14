from discord.ext import commands


class Quiz(commands.Cog):
    """Quiz, desafios diários e duelos entre membros."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Quiz(bot))
