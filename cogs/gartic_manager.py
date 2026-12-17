
import asyncio
import random
import time
import unicodedata

import discord
from discord import app_commands
from discord.ext import commands


WORDS = [
    "Abacaxi", "Abelha", "Avião", "Bicicleta", "Borboleta",
    "Cachorro", "Cadeira", "Caminhão", "Caneta", "Castelo",
    "Cavalo", "Chapéu", "Chave", "Coelho", "Computador",
    "Dragão", "Elefante", "Escada", "Espada", "Estrela",
    "Foguete", "Fantasma", "Girafa", "Guarda-chuva", "Hambúrguer",
    "Helicóptero", "Jacaré", "Janela", "Leão", "Microfone",
    "Montanha", "Navio", "Óculos", "Panda", "Pipoca",
    "Pirata", "Pinguim", "Pizza", "Planeta", "Relógio",
    "Robô", "Sorvete", "Tartaruga", "Telefone", "Trem",
    "Tubarão", "Unicórnio", "Violão", "Vulcão", "Xícara"
]

HINTS = {
    "Abacaxi": ["É uma fruta.", "Tem uma casca espinhosa.", "É muito usado em sucos."],
    "Abelha": ["É um inseto.", "Produz algo doce.", "Vive em colmeias."],
    "Avião": ["É um meio de transporte.", "Viaja pelo céu.", "Possui asas."],
    "Bicicleta": ["É um meio de transporte.", "Possui duas rodas.", "É movida por pedais."],
    "Borboleta": ["É um animal.", "Possui asas coloridas.", "Antes era uma lagarta."],
    "Cachorro": ["É um animal doméstico.", "Costuma latir.", "É conhecido como melhor amigo do homem."],
    "Cadeira": ["É um objeto.", "Pode ter quatro pernas.", "Serve para sentar."],
    "Caminhão": ["É um veículo.", "Transporta cargas.", "É maior que um carro."],
    "Caneta": ["É um objeto de escrita.", "Pode ter várias cores.", "Usa tinta."],
    "Castelo": ["É uma construção.", "Aparece em histórias de reis.", "Pode ter torres."],
    "Cavalo": ["É um animal.", "Pode ser montado.", "Costuma relinchar."],
    "Chapéu": ["É um acessório.", "Pode proteger do sol.", "É usado na cabeça."],
    "Chave": ["É um objeto pequeno.", "Pode ser de metal.", "Abre fechaduras."],
    "Coelho": ["É um animal.", "Tem orelhas compridas.", "Gosta de cenouras nas histórias."],
    "Computador": ["É um equipamento eletrônico.", "Pode executar jogos.", "Possui teclado e monitor."],
    "Dragão": ["É uma criatura fantástica.", "Aparece em histórias.", "Costuma ser representado soltando fogo."],
    "Elefante": ["É um animal.", "É muito grande.", "Possui uma tromba."],
    "Escada": ["É um objeto.", "Ajuda a alcançar lugares altos.", "Possui degraus."],
    "Espada": ["É um objeto.", "Aparece em batalhas medievais.", "Possui uma lâmina."],
    "Estrela": ["Pode ser vista à noite.", "Existe no espaço.", "O Sol é uma delas."],
    "Foguete": ["É um veículo.", "Pode sair da atmosfera.", "É usado em viagens espaciais."],
    "Fantasma": ["É uma criatura sobrenatural.", "Aparece em histórias de terror.", "Costuma ser representado como um espírito."],
    "Girafa": ["É um animal.", "Vive na África.", "Possui um pescoço muito comprido."],
    "Guarda-chuva": ["É um objeto.", "Pode ser dobrável.", "Protege da chuva."],
    "Hambúrguer": ["É uma comida.", "Pode levar queijo.", "Geralmente é servido em um pão."],
    "Helicóptero": ["É um veículo.", "Pode voar.", "Possui hélices no topo."],
    "Jacaré": ["É um animal.", "Vive próximo da água.", "É um réptil."],
    "Janela": ["Faz parte de uma construção.", "Pode ter vidro.", "Permite olhar para fora."],
    "Leão": ["É um animal.", "É conhecido como rei da selva.", "O macho possui uma juba."],
    "Microfone": ["É um equipamento.", "É usado em apresentações.", "Capta a voz."],
    "Montanha": ["É uma formação natural.", "Pode ter neve no topo.", "É mais alta que uma colina."],
    "Navio": ["É um meio de transporte.", "Viaja pela água.", "Pode transportar muitas pessoas."],
    "Óculos": ["É um acessório.", "Pode ter lentes.", "É usado no rosto."],
    "Panda": ["É um animal.", "Possui manchas pretas e brancas.", "Gosta de bambu."],
    "Pipoca": ["É uma comida.", "É muito consumida no cinema.", "É feita de milho."],
    "Pirata": ["É uma personagem.", "Aparece em histórias de aventura.", "Costuma navegar pelos mares."],
    "Pinguim": ["É uma ave.", "Não voa.", "Vive em regiões frias."],
    "Pizza": ["É uma comida.", "Pode ter queijo e molho.", "É dividida em fatias."],
    "Planeta": ["Faz parte do espaço.", "Pode orbitar uma estrela.", "A Terra é um deles."],
    "Relógio": ["É um objeto.", "Pode ser de pulso.", "Mostra as horas."],
    "Robô": ["Pode ser uma máquina.", "Pode executar tarefas.", "Aparece bastante na ficção científica."],
    "Sorvete": ["É uma sobremesa.", "Pode ter vários sabores.", "É servido gelado."],
    "Tartaruga": ["É um animal.", "Pode viver na água ou em terra.", "Possui um casco."],
    "Telefone": ["É um equipamento.", "Permite comunicação.", "Pode fazer chamadas."],
    "Trem": ["É um meio de transporte.", "Anda sobre trilhos.", "Pode ter vários vagões."],
    "Tubarão": ["É um animal.", "Vive no mar.", "É um peixe predador."],
    "Unicórnio": ["É uma criatura fantástica.", "Aparece em contos de fantasia.", "Possui um chifre na testa."],
    "Violão": ["É um instrumento musical.", "Possui cordas.", "Pode ser tocado com os dedos ou palheta."],
    "Vulcão": ["É uma formação geológica.", "Pode entrar em erupção.", "Pode expelir lava."],
    "Xícara": ["É um objeto doméstico.", "Pode ter uma alça.", "É usada para tomar café ou chá."]
}


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(
        character for character in value
        if not unicodedata.combining(character)
    )
    return " ".join(value.strip().split())


class GarticModeSelect(discord.ui.Select):
    def __init__(self, view):
        self.gartic_view = view

        options = [
            discord.SelectOption(
                label="Modo Desenho",
                description="Um jogador desenha e os outros tentam adivinhar.",
                value="drawing",
                emoji="🎨"
            ),
            discord.SelectOption(
                label="Imagens Aleatórias",
                description="Todos recebem a mesma imagem para adivinhar.",
                value="images",
                emoji="🖼️"
            )
        ]

        super().__init__(
            placeholder="Escolha a modalidade da partida...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.gartic_view.host_id:
            await interaction.response.send_message(
                "Somente quem iniciou a partida pode escolher a modalidade.",
                ephemeral=True
            )
            return

        await self.gartic_view.manager.start_game(
            interaction,
            self.values[0]
        )


class GarticStartView(discord.ui.View):
    def __init__(self, manager, host_id: int):
        super().__init__(timeout=180)
        self.manager = manager
        self.host_id = host_id

        self.add_item(GarticModeSelect(self))

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id != self.host_id:
            await interaction.response.send_message(
                "Esse painel pertence a quem iniciou a partida.",
                ephemeral=True
            )
            return False

        return True

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True

        if self.manager.bot.is_closed():
            return

        game = self.manager.active_games.get(self.manager.get_game_key(
            self.manager.last_guild_id,
            self.manager.last_channel_id
        ))

        if game and game["status"] == "waiting":
            try:
                await game["panel"].edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                pass


class GarticManager(commands.Cog):
    gartic = app_commands.Group(
        name="gartic",
        description="Jogos de desenho e adivinhação do LOKI."
    )

    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db
        self.active_games = {}
        self.timer_tasks = {}

    def get_game_key(self, guild_id: int, channel_id: int):
        return guild_id, channel_id

    async def get_active_game(self, guild_id: int, channel_id: int):
        return self.active_games.get(
            self.get_game_key(guild_id, channel_id)
        )

    async def cog_load(self):
        await self.db.execute("""
            UPDATE gartic_games
            SET status = 'finished',
                finished_at = CURRENT_TIMESTAMP
            WHERE status IN ('waiting', 'active', 'paused')
        """)

    async def cog_unload(self):
        for task in self.timer_tasks.values():
            task.cancel()

        self.timer_tasks.clear()

    def build_start_embed(self):
        embed = discord.Embed(
            title="🎨 Gartic do LOKI",
            description=(
                "Prepare a criatividade, porque alguém vai passar vergonha "
                "tentando desenhar uma batata."
            ),
            color=discord.Color.blurple()
        )

        embed.add_field(
            name="📜 Regras da partida",
            value=(
                "⏱️ **60 segundos** por rodada.\n"
                "💡 **3 dicas** durante toda a partida.\n"
                "⏭️ **3 pulos** durante toda a partida.\n"
                "🧊 É possível pausar e retomar o cronômetro.\n"
                "🏁 Resposta correta encerra a rodada.\n"
                "⌛ Quando o tempo acabar, a resposta será revelada.\n"
                "🎮 Quem inicia escolhe a modalidade."
            ),
            inline=False
        )

        embed.add_field(
            name="🎮 Modalidades",
            value=(
                "🎨 **Modo Desenho:** um jogador recebe uma palavra e desenha "
                "para os outros adivinharem.\n\n"
                "🖼️ **Imagens Aleatórias:** todos recebem a mesma imagem "
                "e tentam descobrir o que ela representa."
            ),
            inline=False
        )

        embed.set_footer(
            text="A ordem é opcional. O caos é obrigatório."
        )

        return embed

    def build_game_embed(self, game):
        mode_name = (
            "🎨 Modo Desenho"
            if game["mode"] == "drawing"
            else "🖼️ Imagens Aleatórias"
        )

        status_text = {
            "active": "🟢 Em andamento",
            "paused": "⏸️ Pausada",
            "waiting": "🟡 Aguardando",
            "finished": "🏁 Finalizada"
        }.get(game["status"], "Desconhecido")

        embed = discord.Embed(
            title="🎨 Gartic do LOKI",
            description=f"**Modalidade:** {mode_name}\n**Status:** {status_text}",
            color=discord.Color.blurple()
        )

        embed.add_field(
            name="📊 Rodada",
            value=str(game["round_number"]),
            inline=True
        )

        embed.add_field(
            name="⏱️ Tempo",
            value=f"{max(0, int(game['remaining_seconds']))} segundos",
            inline=True
        )

        embed.add_field(
            name="💡 Dicas",
            value=f"{game['hints_used']}/3",
            inline=True
        )

        embed.add_field(
            name="⏭️ Pulos",
            value=f"{game['skips_used']}/3",
            inline=True
        )

        if game.get("drawer_id"):
            embed.add_field(
                name="🎨 Desenhista",
                value=f"<@{game['drawer_id']}>",
                inline=True
            )

        embed.set_footer(
            text="Use /gartic dica, /gartic skip ou /gartic pause."
        )

        return embed

    async def update_panel(self, game):
        if not game.get("panel"):
            return

        try:
            await game["panel"].edit(
                embed=self.build_game_embed(game)
            )
        except (discord.NotFound, discord.HTTPException):
            pass

    async def start_game(self, interaction, mode: str):
        guild_id = interaction.guild_id
        channel_id = interaction.channel_id

        key = self.get_game_key(guild_id, channel_id)

        existing = self.active_games.get(key)

        if existing and existing["status"] in {
            "waiting", "active", "paused"
        }:
            await interaction.response.edit_message(
                content="Já existe uma partida ativa neste canal.",
                embed=None,
                view=None
            )
            return

        if mode == "images":
            image = await self.db.fetch_one("""
                SELECT *
                FROM gartic_images
                WHERE active = 1
                  AND (guild_id IS NULL OR guild_id = ?)
                ORDER BY RANDOM()
                LIMIT 1
            """, (guild_id,))

            if not image:
                await interaction.response.edit_message(
                    content=(
                        "Ainda não existem imagens cadastradas para essa "
                        "modalidade. Um administrador precisa adicionar "
                        "imagens antes de iniciar uma partida."
                    ),
                    embed=None,
                    view=None
                )
                return

        else:
            image = None

        cursor = await self.db.fetch_one("""
            SELECT id
            FROM gartic_games
            WHERE guild_id = ?
              AND status IN ('waiting', 'active', 'paused')
            LIMIT 1
        """, (guild_id,))

        if cursor:
            await interaction.response.edit_message(
                content="Já existe uma partida ativa neste servidor.",
                embed=None,
                view=None
            )
            return

        word = None

        if mode == "drawing":
            word = random.choice(WORDS)

        await self.db.execute("""
            INSERT INTO gartic_games (
                guild_id,
                channel_id,
                host_id,
                mode,
                status,
                round_number,
                hints_used,
                skips_used,
                remaining_seconds
            )
            VALUES (?, ?, ?, ?, 'active', 0, 0, 0, 60)
        """, (
            guild_id,
            channel_id,
            interaction.user.id,
            mode
        ))

        game_row = await self.db.fetch_one("""
            SELECT id
            FROM gartic_games
            WHERE guild_id = ?
              AND channel_id = ?
              AND host_id = ?
              AND status = 'active'
            ORDER BY id DESC
            LIMIT 1
        """, (
            guild_id,
            channel_id,
            interaction.user.id
        ))

        game_id = game_row["id"]

        await self.db.execute("""
            INSERT OR IGNORE INTO gartic_game_players (
                game_id,
                guild_id,
                user_id
            )
            VALUES (?, ?, ?)
        """, (
            game_id,
            guild_id,
            interaction.user.id
        ))

        game = {
            "id": game_id,
            "guild_id": guild_id,
            "channel_id": channel_id,
            "host_id": interaction.user.id,
            "mode": mode,
            "status": "active",
            "round_number": 1,
            "hints_used": 0,
            "skips_used": 0,
            "remaining_seconds": 60,
            "round_started_at": time.monotonic(),
            "answer": word if mode == "drawing" else image["title"],
            "drawer_id": interaction.user.id if mode == "drawing" else None,
            "image": image,
            "hint_index": 0,
            "panel": None,
            "channel": interaction.channel,
            "used_words": [word] if word else [],
            "used_images": [image["id"]] if image else [],
            "players": {interaction.user.id},
            "round_message": None
        }

        self.active_games[key] = game

        await self.db.execute("""
            INSERT INTO gartic_rounds (
                game_id,
                round_number,
                mode,
                answer,
                drawer_id,
                image_id,
                status,
                started_at
            )
            VALUES (?, 1, ?, ?, ?, ?, 'active', CURRENT_TIMESTAMP)
        """, (
            game_id,
            mode,
            game["answer"],
            game["drawer_id"],
            image["id"] if image else None
        ))

        round_row = await self.db.fetch_one("""
            SELECT id
            FROM gartic_rounds
            WHERE game_id = ?
            ORDER BY id DESC
            LIMIT 1
        """, (game_id,))

        game["current_round_id"] = round_row["id"]

        await interaction.response.edit_message(
            content=None,
            embed=self.build_game_embed(game),
            view=None
        )

        game["panel"] = await interaction.original_response()

        await self.start_round(game)

    async def start_round(self, game):
        channel = game["channel"]

        if game["mode"] == "drawing":
            drawer = await self.bot.fetch_user(game["drawer_id"])

            try:
                await drawer.send(
                    "🎨 **Sua vez de desenhar!**\n"
                    f"A palavra da rodada é: **{game['answer']}**\n"
                    "Envie seu desenho no canal da partida como imagem."
                )
            except discord.HTTPException:
                await channel.send(
                    f"<@{drawer.id}>, não consegui enviar sua palavra "
                    "por mensagem privada. Habilite suas DMs e tente novamente."
                )
                await self.finish_game(
                    game,
                    "A partida foi encerrada porque o desenhista não recebeu a palavra."
                )
                return

            message = await channel.send(
                f"🎨 <@{drawer.id}> está desenhando! "
                "Os demais jogadores podem enviar seus palpites no chat."
            )

        else:
            image = game["image"]

            embed = discord.Embed(
                title="🖼️ O que é isso?",
                description=(
                    "Observe a imagem e tente descobrir o que ela representa. "
                    "Todos estão recebendo o mesmo desafio!"
                ),
                color=discord.Color.blurple()
            )

            embed.set_image(url=image["image_url"])

            message = await channel.send(embed=embed)

        game["round_message"] = message
        game["round_started_at"] = time.monotonic()
        game["remaining_seconds"] = 60

        await self.update_panel(game)

        key = self.get_game_key(
            game["guild_id"],
            game["channel_id"]
        )

        old_task = self.timer_tasks.get(key)

        if old_task and not old_task.done():
            old_task.cancel()

        self.timer_tasks[key] = asyncio.create_task(
            self.run_timer(game)
        )

    async def run_timer(self, game):
        key = self.get_game_key(
            game["guild_id"],
            game["channel_id"]
        )

        try:
            while game["status"] == "active":
                await asyncio.sleep(1)

                if game["status"] != "active":
                    return

                elapsed = time.monotonic() - game["round_started_at"]

                game["remaining_seconds"] = max(
                    0,
                    60 - elapsed
                )

                if int(game["remaining_seconds"]) % 10 == 0:
                    await self.update_panel(game)

                if game["remaining_seconds"] <= 0:
                    await self.end_round(
                        game,
                        reveal=True,
                        reason="O tempo acabou!"
                    )
                    return

        except asyncio.CancelledError:
            return

        finally:
            if self.timer_tasks.get(key) is asyncio.current_task():
                self.timer_tasks.pop(key, None)

    async def end_round(
        self,
        game,
        reveal: bool,
        reason: str,
        winner_id: int = None
    ):
        if game["status"] not in {"active", "paused"}:
            return

        key = self.get_game_key(
            game["guild_id"],
            game["channel_id"]
        )

        task = self.timer_tasks.get(key)

        if task and task is not asyncio.current_task():
            task.cancel()

        answer = game["answer"]

        await self.db.execute("""
            UPDATE gartic_rounds
            SET status = 'finished',
                ended_at = CURRENT_TIMESTAMP,
                winner_id = ?
            WHERE id = ?
        """, (
            winner_id,
            game["current_round_id"]
        ))

        if winner_id:
            await self.db.execute("""
                UPDATE gartic_game_players
                SET score = score + 1
                WHERE game_id = ? AND user_id = ?
            """, (
                game["id"],
                winner_id
            ))

        if reveal:
            await game["channel"].send(
                f"🏁 **{reason}**\n"
                f"A resposta era: **{answer}**"
                + (
                    f"\n🏆 Parabéns, <@{winner_id}>!"
                    if winner_id else ""
                )
            )
        else:
            await game["channel"].send(
                f"🏁 **{reason}**\n"
                + (
                    f"🏆 <@{winner_id}> acertou!"
                    if winner_id else ""
                )
            )

        await self.finish_game(
            game,
            "Partida encerrada."
        )

    async def finish_game(self, game, reason: str):
        key = self.get_game_key(
            game["guild_id"],
            game["channel_id"]
        )

        task = self.timer_tasks.get(key)

        if task and task is not asyncio.current_task():
            task.cancel()

        game["status"] = "finished"

        await self.db.execute("""
            UPDATE gartic_games
            SET status = 'finished',
                finished_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (game["id"],))

        scores = await self.db.fetch_all("""
            SELECT user_id, score
            FROM gartic_game_players
            WHERE game_id = ?
            ORDER BY score DESC
        """, (game["id"],))

        if scores:
            ranking = "\n".join(
                f"**{index}.** <@{row['user_id']}>: "
                f"{row['score']} ponto(s)"
                for index, row in enumerate(scores, start=1)
            )

            await game["channel"].send(
                f"📊 **Placar final**\n{ranking}"
            )

        await self.update_panel(game)

        self.active_games.pop(key, None)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return

        game = await self.get_active_game(
            message.guild.id,
            message.channel.id
        )

        if not game or game["status"] != "active":
            return

        if message.author.id == game["drawer_id"]:
            if game["mode"] == "drawing" and message.attachments:
                valid_attachment = any(
                    attachment.content_type
                    and attachment.content_type.startswith("image/")
                    for attachment in message.attachments
                )

                if valid_attachment:
                    game["players"].add(message.author.id)

                    await message.channel.send(
                        "🖌️ Desenho recebido! Agora é com vocês."
                    )

            return

        guess = normalize_text(message.content)
        answer = normalize_text(game["answer"])

        if not guess:
            return

        await self.db.execute("""
            INSERT OR IGNORE INTO gartic_game_players (
                game_id,
                guild_id,
                user_id
            )
            VALUES (?, ?, ?)
        """, (
            game["id"],
            message.guild.id,
            message.author.id
        ))

        game["players"].add(message.author.id)

        if guess == answer:
            await self.end_round(
                game,
                reveal=False,
                reason="Resposta correta!",
                winner_id=message.author.id
            )

    @gartic.command(
        name="start",
        description="Inicia uma nova partida de Gartic."
    )
    async def start(
        self,
        interaction: discord.Interaction
    ):
        if not interaction.guild:
            await interaction.response.send_message(
                "Esse jogo só pode ser iniciado em um servidor.",
                ephemeral=True
            )
            return

        key = self.get_game_key(
            interaction.guild_id,
            interaction.channel_id
        )

        game = self.active_games.get(key)

        if game and game["status"] in {"waiting", "active", "paused"}:
            await interaction.response.send_message(
                "Já existe uma partida ativa neste canal.",
                ephemeral=True
            )
            return

        view = GarticStartView(
            self,
            interaction.user.id
        )

        await interaction.response.send_message(
            embed=self.build_start_embed(),
            view=view
        )

        self.last_guild_id = interaction.guild_id
        self.last_channel_id = interaction.channel_id

    @gartic.command(
        name="pause",
        description="Pausa ou retoma o cronômetro da partida."
    )
    async def pause(
        self,
        interaction: discord.Interaction
    ):
        game = await self.get_active_game(
            interaction.guild_id,
            interaction.channel_id
        )

        if not game or game["status"] not in {"active", "paused"}:
            await interaction.response.send_message(
                "Não existe uma partida ativa neste canal.",
                ephemeral=True
            )
            return

        if interaction.user.id != game["host_id"]:
            await interaction.response.send_message(
                "Somente quem iniciou a partida pode pausar ou retomar.",
                ephemeral=True
            )
            return

        key = self.get_game_key(
            game["guild_id"],
            game["channel_id"]
        )

        if game["status"] == "active":
            elapsed = time.monotonic() - game["round_started_at"]

            game["remaining_seconds"] = max(
                0,
                60 - elapsed
            )

            game["status"] = "paused"

            task = self.timer_tasks.get(key)

            if task:
                task.cancel()

            await self.db.execute("""
                UPDATE gartic_games
                SET status = 'paused',
                    remaining_seconds = ?
                WHERE id = ?
            """, (
                game["remaining_seconds"],
                game["id"]
            ))

            await interaction.response.send_message(
                "⏸️ Partida pausada. O cronômetro está congelado."
            )

        else:
            game["status"] = "active"
            game["round_started_at"] = (
                time.monotonic()
                - (60 - game["remaining_seconds"])
            )

            await self.db.execute("""
                UPDATE gartic_games
                SET status = 'active'
                WHERE id = ?
            """, (game["id"],))

            self.timer_tasks[key] = asyncio.create_task(
                self.run_timer(game)
            )

            await interaction.response.send_message(
                "▶️ Partida retomada! O tempo restante foi preservado."
            )

        await self.update_panel(game)

    @gartic.command(
        name="skip",
        description="Pula a rodada atual, consumindo um dos três pulos."
    )
    async def skip(
        self,
        interaction: discord.Interaction
    ):
        game = await self.get_active_game(
            interaction.guild_id,
            interaction.channel_id
        )

        if not game or game["status"] != "active":
            await interaction.response.send_message(
                "Não existe uma rodada ativa neste canal.",
                ephemeral=True
            )
            return

        if game["skips_used"] >= 3:
            await interaction.response.send_message(
                "⛔ Os três pulos da partida já foram utilizados.",
                ephemeral=True
            )
            return

        game["skips_used"] += 1

        await self.db.execute("""
            UPDATE gartic_games
            SET skips_used = ?
            WHERE id = ?
        """, (
            game["skips_used"],
            game["id"]
        ))

        await interaction.response.send_message(
            f"⏭️ Pulo utilizado! Restam {3 - game['skips_used']}."
        )

        await self.end_round(
            game,
            reveal=True,
            reason="Rodada pulada!"
        )

    @gartic.command(
        name="dica",
        description="Solicita uma dica sobre a resposta da rodada."
    )
    async def dica(
        self,
        interaction: discord.Interaction
    ):
        game = await self.get_active_game(
            interaction.guild_id,
            interaction.channel_id
        )

        if not game or game["status"] != "active":
            await interaction.response.send_message(
                "Não existe uma rodada ativa neste canal.",
                ephemeral=True
            )
            return

        if game["hints_used"] >= 3:
            await interaction.response.send_message(
                "⛔ As três dicas da partida já foram utilizadas.",
                ephemeral=True
            )
            return

        if game["mode"] == "drawing":
            hints = HINTS.get(game["answer"])

            if not hints:
                hints = [
                    "A resposta pertence ao mundo real ou à fantasia.",
                    "Pense em objetos, animais e lugares.",
                    f"A resposta começa com a letra **{game['answer'][0].upper()}**."
                ]

        else:
            answer = game["answer"]

            hints = [
                f"A resposta possui {len(answer)} letras.",
                f"A resposta começa com a letra **{answer[0].upper()}**.",
                f"A resposta termina com a letra **{answer[-1].upper()}**."
            ]

        hint_index = game["hint_index"]

        if hint_index >= len(hints):
            hint_index = len(hints) - 1

        hint = hints[hint_index]

        game["hint_index"] += 1
        game["hints_used"] += 1

        await self.db.execute("""
            UPDATE gartic_games
            SET hints_used = ?
            WHERE id = ?
        """, (
            game["hints_used"],
            game["id"]
        ))

        await self.db.execute("""
            UPDATE gartic_rounds
            SET hints_used = hints_used + 1
            WHERE id = ?
        """, (game["current_round_id"],))

        await interaction.response.send_message(
            f"💡 **Dica {game['hints_used']}/3:** {hint}"
        )

        await self.update_panel(game)

    @gartic.command(
        name="imagem",
        description="Adiciona uma imagem à coleção do Gartic."
    )
    @app_commands.describe(
        titulo="Nome ou resposta associada à imagem.",
        arquivo="Imagem que será utilizada nas partidas.",
        imagem_url="URL pública de uma imagem, caso não envie arquivo."
    )
    async def imagem(
        self,
        interaction: discord.Interaction,
        titulo: str,
        arquivo: discord.Attachment = None,
        imagem_url: str = None
    ):
        if not interaction.guild:
            await interaction.response.send_message(
                "Esse comando só pode ser utilizado em um servidor.",
                ephemeral=True
            )
            return

        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "Você precisa da permissão Gerenciar Servidor para cadastrar imagens.",
                ephemeral=True
            )
            return

        if not arquivo and not imagem_url:
            await interaction.response.send_message(
                "Envie um arquivo ou informe uma URL pública.",
                ephemeral=True
            )
            return

        if arquivo:
            if not arquivo.content_type or not arquivo.content_type.startswith("image/"):
                await interaction.response.send_message(
                    "O arquivo enviado não parece ser uma imagem.",
                    ephemeral=True
                )
                return

            image_url = arquivo.url
            source_type = "community"

        else:
            if not imagem_url.startswith(("https://", "http://")):
                await interaction.response.send_message(
                    "Informe uma URL HTTP ou HTTPS válida.",
                    ephemeral=True
                )
                return

            image_url = imagem_url
            source_type = "external"

        await self.db.execute("""
            INSERT INTO gartic_images (
                guild_id,
                title,
                image_url,
                source_type,
                source_name,
                source_url,
                uploaded_by,
                active
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
        """, (
            interaction.guild_id,
            titulo.strip(),
            image_url,
            source_type,
            "Comunidade" if source_type == "community" else "URL externa",
            image_url,
            interaction.user.id
        ))

        await interaction.response.send_message(
            f"🖼️ Imagem **{titulo.strip()}** adicionada à coleção do Gartic!",
            ephemeral=True
        )

    @gartic.command(
        name="encerrar",
        description="Encerra a partida atual."
    )
    async def encerrar(
        self,
        interaction: discord.Interaction
    ):
        game = await self.get_active_game(
            interaction.guild_id,
            interaction.channel_id
        )

        if not game:
            await interaction.response.send_message(
                "Não existe uma partida ativa neste canal.",
                ephemeral=True
            )
            return

        if interaction.user.id != game["host_id"]:
            await interaction.response.send_message(
                "Somente quem iniciou a partida pode encerrá-la.",
                ephemeral=True
            )
            return

        await interaction.response.send_message(
            "🛑 Partida encerrada pelo anfitrião."
        )

        await self.finish_game(
            game,
            "Partida encerrada pelo anfitrião."
        )


async def setup(bot):
    await bot.add_cog(GarticManager(bot))
