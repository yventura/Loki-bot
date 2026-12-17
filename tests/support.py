"""Base compartilhada dos testes do Loki Bot.

Cada teste roda com um banco SQLite temporário próprio (criado e
apagado no próprio teste) e um bot falso mínimo: os cogs só guardam
``bot``/``db`` e caches no construtor, então um ``SimpleNamespace``
basta. Nada aqui importa o ponto de entrada do bot nem a configuração
dele, e nenhum teste toca no banco de produção.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

# Raiz do projeto (pasta acima de tests/) no sys.path, para importar
# ``database`` e ``cogs.*`` independente de onde o unittest foi chamado.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database import Database  # noqa: E402

GUILD_ID = 111_000_111
USER_ID = 222_000_222
CHANNEL_ID = 333_000_333


class BotTestCase(unittest.IsolatedAsyncioTestCase):
    """Banco temporário inicializado + bot falso, um por teste."""

    async def asyncSetUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(prefix="loki-test-")
        self.addCleanup(self._tmpdir.cleanup)
        db_path = str(Path(self._tmpdir.name) / "teste.sqlite3")
        self.db = Database(db_path)
        await self.db.initialize()
        self.bot = SimpleNamespace(db=self.db)
        self.guild_id = GUILD_ID
        self.user_id = USER_ID
        self.channel_id = CHANNEL_ID

    async def asyncTearDown(self):
        await self.db.close()

    def make_message(self, content, user_id=None, channel_id=None):
        """Mensagem falsa com o mínimo que o ganho de XP lê."""
        return SimpleNamespace(
            guild=SimpleNamespace(id=self.guild_id),
            author=SimpleNamespace(
                id=self.user_id if user_id is None else user_id,
                bot=False,
                mention="<@222000222>",
            ),
            channel=SimpleNamespace(
                id=self.channel_id if channel_id is None else channel_id,
                send=AsyncMock(),
            ),
            content=content,
        )

    async def member_xp_row(self, user_id=None):
        return await self.db.fetch_one(
            "SELECT xp, level FROM member_xp WHERE guild_id = ? AND user_id = ?",
            (self.guild_id, self.user_id if user_id is None else user_id),
        )
