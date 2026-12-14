import asyncio
import logging

from dotenv import load_dotenv

# Carrega as variáveis antes dos demais módulos.
load_dotenv()

from config import settings
from bot import VenturaBot


logging.basicConfig(
    level=getattr(
        logging,
        settings.log_level.upper(),
        logging.DEBUG
    ),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger("ventura")


async def main():
    if not settings.discord_token:
        raise RuntimeError(
            "DISCORD_TOKEN não configurado. "
            "Verifique o arquivo .env."
        )

    bot = VenturaBot()

    async with bot:
        await bot.start(settings.discord_token)


if __name__ == "__main__":
    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        logger.info("Ventura Bot encerrado pelo usuário.")

    except Exception:
        logger.exception("Erro fatal ao iniciar o Ventura Bot.")