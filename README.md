# Temporal Graph Memory — Plugin Prototype

A tiny demo of a chat UI with a live **entity-relationship graph** that builds itself in the background as you talk. The graph is the "memory" layer — it updates after each turn without blocking the conversation.

- **Backend**: FastAPI (`server.py`) — streams chat replies and runs background extraction via OpenRouter.
- **Frontend**: Single `index.html` — chat on one side, force-directed graph on the other.

## Quick start

```bash
# 1. Clone & enter
git clone <your-repo-url>
cd graph_plugin_prototype

# 2. Create a virtualenv and install deps
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Add your OpenRouter key
cp .env.example .env
# then edit .env and paste your key

# 4. Run
uvicorn server:app --reload
```

Open <http://localhost:8000> and start chatting. The graph on the right fills in as you go.

## Endpoints

| Method | Path       | Purpose                                                |
| ------ | ---------- | ------------------------------------------------------ |
| `GET`  | `/`        | Serves `index.html`                                    |
| `POST` | `/chat`    | Streams the AI reply token-by-token (SSE)              |
| `POST` | `/extract` | Returns `{entities, edges}` extracted from one turn    |

## Configuration

| Env var            | Default                   | Notes                                   |
| ------------------ | ------------------------- | --------------------------------------- |
| `OPENROUTER_API`   | *(required)*              | Your OpenRouter key                     |
| `OPENROUTER_MODEL` | `deepseek/deepseek-chat`  | Any OpenRouter model id                 |

## Notes

- `.env` is gitignored — never commit your API key.
- The frontend calls `/extract` *after* each completed turn, so the graph update is non-blocking.
- See `WHAT_IS_MISSING.md` for known gaps and future ideas.
