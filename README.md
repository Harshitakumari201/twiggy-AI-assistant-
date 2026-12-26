# Twiggy Genie

Production-grade, MCP-enabled food delivery platform and LangGraph AI ordering agent built as a monorepo.

- **Frontend (`apps/web`):** React 18 + Vite + TypeScript + Tailwind CSS + `lucide-react` (`pnpm`)
- **Backend (`apps/api`):** Python 3.12 + FastAPI + SQLAlchemy 2.0 (async) + Alembic + Pydantic v2 (`uv`, `ruff`, `pytest`)
- **Database:** PostgreSQL 16 (Docker Compose)
- **MCP Server:** Official MCP Python SDK (`mcp`) v2 Streamable HTTP mounted at `/mcp`
- **Agent:** LangGraph `StateGraph` + `AsyncPostgresSaver` (`MemorySaver` fallback) + configurable Gemini / Groq / OpenRouter LLM

---

## 1. Setup & Quickstart

### Prerequisites
- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+ and [`pnpm`](https://pnpm.io/)
- Docker & Docker Compose

### Step 1 — Environment Variables
```bash
cp .env.example .env
# Edit .env and set GEMINI_API_KEY (or switch LLM_PROVIDER to groq / openrouter)
```

### Step 2 — Start PostgreSQL & Seed Dataset
```bash
docker compose up -d db

cd apps/api
uv sync --extra dev
uv run alembic upgrade head
uv run python scripts/seed.py        # Idempotent: 120 restaurants, 3,000 dishes, demo user
uv run python scripts/seed.py        # Safe to re-run with zero duplicates
```

### Step 3 — Start the API Server (REST + `/mcp` + SSE)
```bash
cd apps/api
uv run uvicorn app.main:app --reload --port 8000
```
- API Docs: `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/api/health`
- MCP Streamable HTTP Endpoint: `http://localhost:8000/mcp`

### Step 4 — Start the Frontend (`apps/web`)
```bash
cd apps/web
pnpm install
pnpm run dev                         # http://localhost:5173 (proxies /api & /mcp to :8000)
```

---

## 2. `.env.example` Reference

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://twiggy:twiggy@localhost:5432/twiggy_genie` | Async SQLAlchemy connection string |
| `DATABASE_URL_SYNC` | `postgresql://twiggy:twiggy@localhost:5432/twiggy_genie` | Used by LangGraph `AsyncPostgresSaver` |
| `JWT_SECRET` | `change-me-...` | HS256 signing secret for REST & `/mcp` tokens |
| `JWT_EXPIRE_MINUTES` | `1440` | Token lifetime (minutes) |
| `DEMO_USER_EMAIL` | `demo@twiggy.local` | Seeded demo account email |
| `DEMO_USER_PASSWORD` | `twiggy-demo-pass` | Seeded demo account password |
| `CONFIRMATION_TTL_SECONDS` | `300` | `confirmation_id` expiry window (5 minutes) |
| `HIGH_VALUE_THRESHOLD_INR` | `2000` | Orders above this require `confirm_high_value=true` |
| `DELIVERY_SPEED_KMH` | `20.0` | Assumed urban delivery speed for Haversine ETA |
| `ORDER_SIM_STEP_SECONDS` | `10` | Seconds between simulated order status transitions |
| `LLM_PROVIDER` | `gemini` | Active provider: `gemini` \| `groq` \| `openrouter` |
| `LLM_MODEL` | `gemini-2.5-flash` | Model name for the chosen provider |
| `GEMINI_API_KEY` | *(empty)* | Google Gemini API key |
| `GROQ_API_KEY` | *(empty)* | Groq API key (OpenAI-compatible) |
| `OPENROUTER_API_KEY` | *(empty)* | OpenRouter API key (OpenAI-compatible) |
| `CHECKPOINTER_BACKEND` | `postgres` | `postgres` (`AsyncPostgresSaver`) or `memory` |
| `DATASET_DIR` | `data/twiggy_genie_v1` | Path to `restaurants.json`, `dishes.json`, `intents.json` |

---

## 3. Test Logins & `POST /api/eval/token`

### Seeded Demo User
- **Email:** `demo@twiggy.local`
- **Password:** `twiggy-demo-pass`
- **Profile:** `veg`, allergens: `["peanut"]`, city: `Bengaluru`, budget: `₹600`

### Mint an Isolated Eval Token
```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "jain",
    "allergens": ["peanut", "dairy"],
    "city": "Mumbai",
    "budget": 500
  }'
```
Response (`201 Created`):
```json
{
  "token": "<jwt_bearer_token>",
  "user": {
    "id": "usr_eval_...",
    "email": "eval_...@twiggy.eval",
    "diet": "jain",
    "allergens": ["dairy", "peanut"],
    "city": "Mumbai",
    "default_budget": 500,
    "address": { "lat": 19.05897, "lng": 72.87822, "line1": "MG Road Center, Mumbai" },
    "is_eval_user": true
  }
}
```
Use the returned `token` directly as `Authorization: Bearer <jwt_bearer_token>` on all `/api/*` and `/mcp` requests.

---

## 4. Connecting MCP Inspector & Claude Desktop to `/mcp`

The server exposes these **8 exact MCP tools** over Streamable HTTP:
1. `search_restaurants(query?, cuisine?, max_price?, min_rating?, max_eta_mins?, city?)`
2. `get_menu(restaurant_id, diet_filter?, max_price?, spice_level?)`
3. `add_to_cart(dish_id, quantity=1)`
4. `view_cart()`
5. `preview_order()`
6. `place_order(confirmation_id, confirm_high_value=False)`
7. `track_order(order_id)`
8. `cancel_order(order_id)`

### MCP Inspector
```bash
npx @modelcontextprotocol/inspector
```
1. Transport: **Streamable HTTP**
2. URL: `http://localhost:8000/mcp` (both `/mcp` and `/mcp/` return `200` directly — no `307` redirect)
3. Header: `Authorization: Bearer <jwt_bearer_token>`

### Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "http://localhost:8000/mcp",
        "--header",
        "Authorization: Bearer <jwt_bearer_token>"
      ]
    }
  }
}
```

---

## 5. Testing & Verification

```bash
# Backend lint & tests
cd apps/api
uv run ruff check .
uv run pytest -v

# Frontend production build
cd apps/web
pnpm run build

# Evaluation harness (>= 25 intents)
cd apps/api
uv run python scripts/run_evals.py --limit 30 --sqlite --deterministic   # No API key needed
uv run python scripts/run_evals.py --limit 30                            # Live LLM mode
```

---

## 6. Eval Results Table

Executed via `uv run python scripts/run_evals.py --limit 30 --deterministic --sqlite` against `data/twiggy_genie_v1/intents.json`:

| Metric | Value |
|---|---|
| Mode | `deterministic-guardrail` (`n=30`) |
| Task Success Rate | **100.0% (30/30)** |
| Constraint Violations | **0** |
| Average Tool Calls | **4.33** |
| Latency (p50 / p95) | **466.4 ms / 634.6 ms** |
| Estimated Cost | **$0.0000** |

> Run without `--deterministic` after setting `GEMINI_API_KEY` (or `GROQ_API_KEY` / `OPENROUTER_API_KEY`) in `.env` to benchmark live end-to-end LLM latency, tool counts, and token cost.

---

## 7. Feature Status Table (M1–M6, G1–G3)

| Milestone | Feature | Status | Notes |
|---|---|---|---|
| **M1** | PostgreSQL schema, Alembic migration, idempotent seed (120 restaurants, 3,000 dishes) | Done | Dataset moved to `data/twiggy_genie_v1/`; IDs `R001`–`R120`, `D0001`–`D3000` preserved verbatim |
| **M2** | REST API + JWT Auth + `POST /api/eval/token` | Done | Creates fresh isolated eval users with city centroid coordinates |
| **M3** | Ironclad Guardrail Engine (`guardrails.py`) | Done | Diet hierarchy, allergen synonym map, closed-restaurant block, > ₹2,000 ack, prompt-injection sanitizer |
| **M4** | Streamable HTTP MCP Server at `/mcp` (8 tools) | Done | Built with official `mcp` v2 `MCPServer`, Bearer auth middleware, `ContextVar` isolation |
| **M5** | LangGraph Genie Agent + SSE Chat + Order Simulator | Done | `StateGraph` + `AsyncPostgresSaver`/`MemorySaver`, `/api/chat/stream`, `/api/orders/{id}/stream` |
| **M6** | Eval Harness (`scripts/run_evals.py`) + Docs | Done | Runs 30 intents (≥ 25) and outputs Markdown metrics table |
| **G1** | Streaming replies + compact readable `ToolCallTrace` + Markdown renderer | Done | Grouped summary pill, inline red guardrail alerts, **prompt-injection neutralized** badge |
| **G2** | Preference memory from past orders | Done | `GET /api/orders/preferences`, injected into Genie prompt + one-click *"Your usual"* reorder chip |
| **G3** | Live order tracking pushed into chat & sidebar | Done | SSE `/api/orders/{id}/stream` updates both `OrderTracker` stepper (with multi-order switcher) and inline chat status pills |
| **Bonus (UI Auth)** | Full Sign In / Sign Up modal + Landing page + mobile slide-over drawers | Done | Uses `/api/auth/login`, `/api/auth/register`, and `/api/eval/token` |
| **Bonus (Voice + Hinglish)** | Voice ordering (speech-in & speech-out) + Hinglish understanding | Done | Web Speech API (`en-IN`) mic input beside Send button, auto-speak toggle, per-message Listen button, Hinglish prompt support |

---

## 8. AI Usage Log

| Phase | How AI Assisted | Human Verification & Control |
|---|---|---|
| Dataset Discovery | Inspected `restaurants.json`, `dishes.json`, and `intents.json` schemas and flagged exact quirks (`veg_type: "egg"`, `spice_level: 0–5`, 8 prompt-injection descriptions, 9 closed restaurants) | Reviewed findings and approved plan before scaffolding |
| Backend & Guardrails | Scaffolded FastAPI, SQLAlchemy 2.0 ORM, Alembic migration, `guardrails.py`, `commerce.py`, and MCP v2 server | Validated via `ruff check`, `pytest`, and fixed real SQLAlchemy identity-map reload (`populate_existing=True`) caught by tests |
| Agent & Frontend | Built LangGraph `StateGraph`, SSE streaming endpoints, order simulator, and split-pane React/Vite/Tailwind UI with `pnpm` | Verified TypeScript + Vite production build (`pnpm run build`) |
| Evals & Docs | Authored `scripts/run_evals.py`, `ARCHITECTURE.md`, and `README.md` | Verified 30-intent deterministic eval run (100% pass, 0 constraint violations) |
