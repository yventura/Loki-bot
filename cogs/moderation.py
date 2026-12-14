from discord.ext import commands


class Moderation(commands.Cog):
    """Ferramentas de moderação, anti-spam e logs administrativos."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Moderation(bot))
