
import logging
import string
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands


logger = logging.getLogger(__name__)

# Placeholders aceitos nas mensagens personalizadas (Fase 0.3).
ALLOWED_PLACEHOLDERS = {"membro", "nome", "servidor", "membros", "id"}

DEFAULT_WELCOME_MESSAGE = (
    "Sua chegada não passou despercebida, {membro}.\n"
    "A partir de agora, você faz parte deste reino de caos."
)
DEFAULT_GOODBYE_MESSAGE = "**{nome}** deixou o Server do Caos."


def validate_template(message: str):
    """Retorna uma mensagem de erro se o template for inválido.

    Sem isso, um placeholder errado (ex.: {usuario}) só quebrava
    na hora de enviar a boas-vindas, em silêncio, para sempre.
    """
    try:
        fields = [
            field_name
            for _, field_name, _, _ in string.Formatter().parse(message)
            if field_name is not None
        ]
    except ValueError:
        return (
            "A mensagem tem chaves malformadas. Use apenas os "
            "placeholders: {membro}, {nome}, {servidor}, "
            "{membros} e {id}."
        )

    for field in fields:
        # Rejeita {}, {0}, {membro.nome}, {membro[0]} etc.
        if field not in ALLOWED_PLACEHOLDERS:
            return (
                f"O placeholder {{{field}}} não existe. Use apenas: "
                "{membro}, {nome}, {servidor}, {membros} e {id}."
            )

    return None


class WelcomeManager(commands.Cog):
    """Sistema de boas-vindas, despedidas e cargos automáticos do LOKI."""

    boasvindas = app_commands.Group(
        name="boasvindas",
        description="Configura o sistema de boas-vindas do servidor."
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        await self.bot.db.execute("""
            CREATE TABLE IF NOT EXISTS welcome_settings (
                guild_id INTEGER PRIMARY KEY,
                welcome_channel_id INTEGER,
                goodbye_channel_id INTEGER,
                welcome_message TEXT,
                goodbye_message TEXT,
                auto_role_id INTEGER,
                updated_at TEXT
            )
        """)

    async def get_settings(self, guild_id: int):
        return await self.bot.db.fetch_one("""
            SELECT *
            FROM welcome_settings
            WHERE guild_id = ?
        """, (guild_id,))

    async def update_setting(
        self,
        guild_id: int,
        column: str,
        value
    ):
        allowed_columns = {
            "welcome_channel_id",
            "goodbye_channel_id",
            "welcome_message",
            "goodbye_message",
            "auto_role_id"
        }

        if column not in allowed_columns:
            raise ValueError("Configuração inválida.")

        settings = await self.get_settings(guild_id)

        if settings is None:
            await self.bot.db.execute(f"""
                INSERT INTO welcome_settings (
                    guild_id,
                    {column},
                    updated_at
                )
                VALUES (?, ?, ?)
            """, (
                guild_id,
                value,
                datetime.now(timezone.utc).isoformat()
            ))
        else:
            await self.bot.db.execute(f"""
                UPDATE welcome_settings
                SET {column} = ?, updated_at = ?
                WHERE guild_id = ?
            """, (
                value,
                datetime.now(timezone.utc).isoformat(),
                guild_id
            ))

    def format_message(
        self,
        message: str,
        member: discord.Member
    ) -> str:
        return message.format(
            membro=member.mention,
            nome=member.display_name,
            servidor=member.guild.name,
            membros=member.guild.member_count or 0,
            id=member.id
        )

    def format_message_safe(
        self,
        message: str,
        member: discord.Member,
        fallback: str
    ) -> str:
        """Formata sem quebrar: template inválido (ex.: salvo antes
        da validação) cai para a mensagem padrão em vez de matar
        o listener de entrada/saída em silêncio."""
        try:
            return self.format_message(message, member)
        except (KeyError, IndexError, ValueError, AttributeError):
            logger.warning(
                "Template de boas-vindas/despedida inválido na "
                "guilda %s; usando mensagem padrão.",
                member.guild.id
            )
            return self.format_message(fallback, member)

    def build_welcome_embed(
        self,
        member: discord.Member,
        message: str
    ) -> discord.Embed:
        embed = discord.Embed(
            title="☠️ UM NOVO SER SURGIU DAS TREVAS",
            description=(
                f"**As portas do abismo se abriram...**\n\n"
                f"{message}\n\n"
                "**Antes de mergulhar nas trevas:**\n\n"
                "📜 Conheça as regras.\n"
                "🩸 Explore os canais.\n"
                "🔥 Encontre seus aliados.\n"
                "⚔️ Prove seu valor na Jornada do Caos."
            ),
            color=discord.Color.from_rgb(115, 20, 35),
            timestamp=datetime.now(timezone.utc)
        )

        embed.set_thumbnail(url=member.display_avatar.url)

        embed.add_field(
            name="ALMAS PRESENTES",
            value=f"**{member.guild.member_count or 0}** membros",
            inline=True
        )

        embed.add_field(
            name="IDENTIFICAÇÃO",
            value=member.mention,
            inline=True
        )

        embed.set_footer(
            text="SERVER DO CAOS • QUE O CAOS TE RECEBA."
        )

        return embed

    def build_goodbye_embed(
        self,
        member: discord.Member,
        message: str
    ) -> discord.Embed:
        embed = discord.Embed(
            title="🩸 UMA ALMA DEIXOU O ABISMO",
            description=(
                f"{message}\n\n"
                "As sombras voltam a se fechar...\n"
                "Até que nossos caminhos se cruzem novamente."
            ),
            color=discord.Color.from_rgb(65, 15, 25),
            timestamp=datetime.now(timezone.utc)
        )

        embed.set_thumbnail(url=member.display_avatar.url)

        embed.add_field(
            name="ALMAS RESTANTES",
            value=f"**{member.guild.member_count or 0}** membros",
            inline=True
        )

        embed.set_footer(
            text="SERVER DO CAOS • NEM TODAS AS ALMAS PERMANECEM."
        )

        return embed

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return

        settings = await self.get_settings(member.guild.id)

        if not settings:
            return

        role_id = settings["auto_role_id"]

        if role_id:
            role = member.guild.get_role(role_id)

            if role:
                try:
                    await member.add_roles(
                        role,
                        reason="Cargo automático de entrada"
                    )
                except discord.Forbidden:
                    logging.warning(
                        "Sem permissão para atribuir cargo automático em %s.",
                        member.guild.name
                    )
                except discord.HTTPException:
                    logging.exception(
                        "Erro ao atribuir cargo automático para %s.",
                        member
                    )

        channel_id = settings["welcome_channel_id"]

        if not channel_id:
            return

        channel = member.guild.get_channel(channel_id)

        if not isinstance(channel, discord.TextChannel):
            return

        message = settings["welcome_message"] or DEFAULT_WELCOME_MESSAGE

        try:
            formatted_message = self.format_message_safe(
                message, member, DEFAULT_WELCOME_MESSAGE
            )

            await channel.send(
                embed=self.build_welcome_embed(
                    member,
                    formatted_message
                )
            )

        except discord.HTTPException:
            logging.exception(
                "Erro ao enviar boas-vindas para %s.",
                member
            )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        settings = await self.get_settings(member.guild.id)

        if not settings:
            return

        channel_id = settings["goodbye_channel_id"]

        if not channel_id:
            return

        channel = member.guild.get_channel(channel_id)

        if not isinstance(channel, discord.TextChannel):
            return

        message = settings["goodbye_message"] or DEFAULT_GOODBYE_MESSAGE

        try:
            formatted_message = self.format_message_safe(
                message, member, DEFAULT_GOODBYE_MESSAGE
            )

            await channel.send(
                embed=self.build_goodbye_embed(
                    member,
                    formatted_message
                )
            )

        except discord.HTTPException:
            logging.exception(
                "Erro ao enviar despedida de %s.",
                member
            )

    @boasvindas.command(
        name="configurar",
        description="Define o canal de boas-vindas."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def configurar(
        self,
        interaction: discord.Interaction,
        canal: discord.TextChannel
    ):
        await self.update_setting(
            interaction.guild_id,
            "welcome_channel_id",
            canal.id
        )

        embed = discord.Embed(
            title="☠️ PORTÕES CONFIGURADOS",
            description=(
                f"As almas recém-chegadas serão recebidas em {canal.mention}."
            ),
            color=discord.Color.from_rgb(115, 20, 35)
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    @boasvindas.command(
        name="despedida",
        description="Define o canal de despedidas."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def despedida(
        self,
        interaction: discord.Interaction,
        canal: discord.TextChannel
    ):
        await self.update_setting(
            interaction.guild_id,
            "goodbye_channel_id",
            canal.id
        )

        await interaction.response.send_message(
            f"🩸 As despedidas serão enviadas em {canal.mention}.",
            ephemeral=True
        )

    @boasvindas.command(
        name="mensagem",
        description="Personaliza a mensagem de boas-vindas."
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        texto="Mensagem personalizada para novos membros."
    )
    async def mensagem(
        self,
        interaction: discord.Interaction,
        texto: str
    ):
        if len(texto) > 1000:
            await interaction.response.send_message(
                "A mensagem deve ter no máximo 1000 caracteres.",
                ephemeral=True
            )
            return

        template_error = validate_template(texto)
        if template_error:
            await interaction.response.send_message(
                template_error,
                ephemeral=True
            )
            return

        await self.update_setting(
            interaction.guild_id,
            "welcome_message",
            texto
        )

        await interaction.response.send_message(
            "🔥 Mensagem de boas-vindas atualizada.",
            ephemeral=True
        )

    @boasvindas.command(
        name="mensagem_saida",
        description="Personaliza a mensagem de despedida."
    )
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        texto="Mensagem personalizada para membros que saírem."
    )
    async def mensagem_saida(
        self,
        interaction: discord.Interaction,
        texto: str
    ):
        if len(texto) > 1000:
            await interaction.response.send_message(
                "A mensagem deve ter no máximo 1000 caracteres.",
                ephemeral=True
            )
            return

        template_error = validate_template(texto)
        if template_error:
            await interaction.response.send_message(
                template_error,
                ephemeral=True
            )
            return

        await self.update_setting(
            interaction.guild_id,
            "goodbye_message",
            texto
        )

        await interaction.response.send_message(
            "🩸 Mensagem de despedida atualizada.",
            ephemeral=True
        )

    @boasvindas.command(
        name="cargo",
        description="Define o cargo automático para novos membros."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def cargo(
        self,
        interaction: discord.Interaction,
        cargo: discord.Role
    ):
        if cargo.is_default():
            await interaction.response.send_message(
                "Não é possível configurar @everyone como cargo automático.",
                ephemeral=True
            )
            return

        if cargo >= interaction.guild.me.top_role:
            await interaction.response.send_message(
                "Meu cargo precisa estar acima do cargo que desejo atribuir.",
                ephemeral=True
            )
            return

        await self.update_setting(
            interaction.guild_id,
            "auto_role_id",
            cargo.id
        )

        await interaction.response.send_message(
            f"🔥 O cargo {cargo.mention} será atribuído aos novos membros.",
            ephemeral=True
        )

    @boasvindas.command(
        name="status",
        description="Exibe as configurações de boas-vindas."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def status(self, interaction: discord.Interaction):
        settings = await self.get_settings(interaction.guild_id)

        if not settings:
            await interaction.response.send_message(
                "⚠️ O sistema de boas-vindas ainda não foi configurado.",
                ephemeral=True
            )
            return

        welcome_channel = interaction.guild.get_channel(
            settings["welcome_channel_id"]
        ) if settings["welcome_channel_id"] else None

        goodbye_channel = interaction.guild.get_channel(
            settings["goodbye_channel_id"]
        ) if settings["goodbye_channel_id"] else None

        role = interaction.guild.get_role(
            settings["auto_role_id"]
        ) if settings["auto_role_id"] else None

        embed = discord.Embed(
            title="☠️ CENTRAL DO ABISMO",
            description="Configurações atuais do sistema de boas-vindas.",
            color=discord.Color.from_rgb(115, 20, 35)
        )

        embed.add_field(
            name="🔥 Boas-vindas",
            value=welcome_channel.mention if welcome_channel else "Não configurado",
            inline=False
        )

        embed.add_field(
            name="🩸 Despedidas",
            value=goodbye_channel.mention if goodbye_channel else "Não configurado",
            inline=False
        )

        embed.add_field(
            name="⚔️ Cargo automático",
            value=role.mention if role else "Não configurado",
            inline=False
        )

        embed.add_field(
            name="📝 Mensagem personalizada",
            value="Configurada" if settings["welcome_message"] else "Padrão",
            inline=True
        )

        embed.add_field(
            name="📝 Mensagem de saída",
            value="Configurada" if settings["goodbye_message"] else "Padrão",
            inline=True
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    @boasvindas.command(
        name="testar",
        description="Visualiza a mensagem de boas-vindas."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def testar(self, interaction: discord.Interaction):
        settings = await self.get_settings(interaction.guild_id)

        if not settings or not settings["welcome_channel_id"]:
            await interaction.response.send_message(
                "Configure primeiro o canal com `/boasvindas configurar`.",
                ephemeral=True
            )
            return

        channel = interaction.guild.get_channel(
            settings["welcome_channel_id"]
        )

        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "O canal configurado não existe mais.",
                ephemeral=True
            )
            return

        message = settings["welcome_message"] or DEFAULT_WELCOME_MESSAGE

        await channel.send(
            embed=self.build_welcome_embed(
                interaction.user,
                self.format_message_safe(
                    message, interaction.user, DEFAULT_WELCOME_MESSAGE
                )
            )
        )

        await interaction.response.send_message(
            f"🔥 Mensagem de teste enviada em {channel.mention}.",
            ephemeral=True
        )

    @boasvindas.command(
        name="remover_cargo",
        description="Desativa a atribuição automática de cargo."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def remover_cargo(self, interaction: discord.Interaction):
        await self.update_setting(
            interaction.guild_id,
            "auto_role_id",
            None
        )

        await interaction.response.send_message(
            "O cargo automático foi desativado.",
            ephemeral=True
        )

    @boasvindas.command(
        name="remover_configuracao",
        description="Desativa o sistema de boas-vindas e despedidas."
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def remover_configuracao(self, interaction: discord.Interaction):
        await self.bot.db.execute("""
            DELETE FROM welcome_settings
            WHERE guild_id = ?
        """, (interaction.guild_id,))

        await interaction.response.send_message(
            "As configurações de boas-vindas, despedidas e cargo automático foram removidas.",
            ephemeral=True
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(WelcomeManager(bot))
