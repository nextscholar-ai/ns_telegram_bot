# ns_telegram_bot

A Telegram bot that acts as a frontend to a local AI agent. Users interact through an inline topic menu (Math, Science, English) or free text. All messages are forwarded to a local agent API which can be wired to any AI backend (Ollama, OpenAI, LangGraph, etc.).

## Architecture

Two components run in the same process:

| Component | File | Description |
|---|---|---|
| Telegram bot | `bot.py` | Polls Telegram, handles messages, menus, and file uploads |
| Agent API | `agent_api.py` | FastAPI server on `127.0.0.1:7654` — the AI backend integration point |

The `nsbot` entry point (`src/nsbot/__init__.py`) starts both together.

## Features

- Inline topic menu with subtopic selection (Math, Science, English)
- Persistent bottom bar with Menu and Reset Topic buttons
- File and photo upload support — files saved to `inbox/`
- Session context — selected topic is prepended to every message
- Allowlist — only specified Telegram user IDs can interact with the bot
- Typing indicator while the agent is processing
- Long reply chunking (splits responses over 4000 characters)

## Requirements

- Python 3.12+
- [uv](https://github.com/astral-sh/uv) package manager

## Setup

### 1. Clone the repo

```bash
git clone https://github.com/nextscholar-ai/ns_telegram_bot.git
cd ns_telegram_bot
```

### 2. Create a virtual environment and install dependencies

```bash
uv venv
uv pip install -e .
```

### 3. Configure environment variables

Copy the example and fill in your values:

```bash
cp .env.example .env
```

Edit `.env`:

```env
TELEGRAM_BOT_TOKEN=your-token-from-botfather
ALLOWED_USER_IDS=123456789,987654321
AGENT_BASE_URL=http://127.0.0.1:7654
AGENT_TIMEOUT_S=180
```

- Get your bot token from [@BotFather](https://t.me/BotFather) on Telegram
- Get your Telegram user ID from [@userinfobot](https://t.me/userinfobot)

### 4. Run

**Windows:**
```bat
run_bot_server.bat
```

**Linux / Mac:**
```bash
source .venv/bin/activate
nsbot
```

This starts the agent API on port `7654` and the Telegram bot together.

## Running with Docker

```bash
docker compose up -d
```

Logs:
```bash
docker compose logs -f
```

Stop:
```bash
docker compose down
```

## Plugging in an AI backend

Open `agent_api.py` and replace the body of `run_local_agent()` with your agent call:

```python
async def run_local_agent(
    session_id: str,
    user_id: int,
    message: str,
    attachment_path: str | None = None,
) -> str:
    # Example: call Ollama
    # Example: call OpenAI
    # Example: invoke a LangGraph agent
    ...
```

The function receives the session ID, Telegram user ID, the message text (with topic prefix if set), and an optional path to a downloaded file.

## CI/CD

Pushing to `main` triggers a GitHub Actions workflow that SSHes into the Linux server, pulls the latest code, rebuilds the Docker image, and restarts the container.

Required GitHub Secrets:

| Secret | Description |
|---|---|
| `SSH_PRIVATE_KEY` | Private key for SSH access to the server |
| `TELEGRAM_BOT_TOKEN` | Bot token |
| `ALLOWED_USER_IDS` | Comma-separated Telegram user IDs |

## Project Structure

```
ns_telegram_bot/
├── bot.py                  # Telegram bot
├── agent_api.py            # FastAPI agent bridge
├── menus.py                # Inline menu definitions
├── src/nsbot/__init__.py   # Entry point (starts both components)
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── pyproject.toml
└── .github/
    └── workflows/
        └── deploy.yml      # CI/CD pipeline
```
