# Loki Bot

Base inicial do bot Discord, preparada para desenvolvimento local e futura migração para Linux/Oracle Cloud.

Desenvolvido por Ventura Dev.

## Requisitos

- Python 3.11 ou superior (64 bits)
- Git (opcional, recomendado)
- VS Code (recomendado)

## Instalação no Windows

Abra o PowerShell dentro da pasta do projeto:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edite o arquivo `.env` e informe `DISCORD_TOKEN`.

Para iniciar:

```powershell
python main.py
```

## Configuração no Discord Developer Portal

1. Acesse https://discord.com/developers/applications
2. Crie uma aplicação e adicione um Bot.
3. Copie o token do bot e coloque no `.env`. Nunca publique esse arquivo.
4. Em OAuth2 > URL Generator, selecione os escopos `bot` e `applications.commands`.
5. Conceda permissões iniciais: View Channels, Send Messages, Embed Links, Read Message History e Connect/Speak quando o player de música for implementado.
6. Convide o bot para um servidor de testes.

Para desenvolvimento, informe o ID do servidor em `TEST_GUILD_ID` no `.env`. Ative o Modo Desenvolvedor no Discord, clique com o botão direito no servidor e copie o ID.

## Intents

A base usa Guilds, Members e Voice States. Para funcionalidades que leem conteúdo de mensagens, será necessário avaliar e habilitar Message Content Intent no Developer Portal. A versão inicial não precisa dele.

## Comandos iniciais

- `/ping`: verifica a conexão e mostra a latência.
- `/ajuda`: lista os módulos planejados.

## Estrutura

- `main.py`: ponto de entrada.
- `bot.py`: configuração e ciclo de vida do bot.
- `config.py`: configurações por ambiente.
- `database.py`: banco SQLite e tabelas iniciais.
- `cogs/`: módulos independentes.

## Segurança

- Não envie o token do bot por chat, prints ou repositórios.
- Não coloque `.env` no Git.
- Se o token vazar, redefina-o no Developer Portal imediatamente.
- Use um servidor de testes antes de adicionar o bot à comunidade principal.

## Observação

Os módulos em `cogs/` são esqueletos carregáveis. As funcionalidades serão implementadas e testadas por etapas. A integração musical será limitada a fontes e métodos permitidos pelos serviços envolvidos.
