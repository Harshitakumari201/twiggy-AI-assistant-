# Twiggy Genie — Architecture & Design Rationale

Twiggy Genie is a production-grade, MCP-enabled food delivery platform and multi-turn AI ordering agent. Its core principle is **defense in depth**: language models are treated as untrusted planners, while every safety, financial, and authorization invariant is enforced deterministically in Python code and PostgreSQL transactions.

---

## 1. System Architecture

```mermaid
flowchart TB
    subgraph Client["Clients"]
        Web["apps/web (React + Vite + Tailwind + pnpm)"]
        ExtMCP["External MCP Clients (MCP Inspector / Claude Desktop)"]
    end

    subgraph API["apps/api (FastAPI, Python 3.12)"]
        REST["REST Routers (/api/auth, /restaurants, /cart, /orders, /eval/token)"]
        ChatSSE["POST /api/chat/stream (SSE)"]
        OrderSSE["GET /api/orders/{id}/stream (SSE)"]
        MCP["Streamable HTTP MCP Server (/mcp)"]
        AuthMW["JWT Bearer Middleware + ContextVar"]
    end

    subgraph Agent["LangGraph Genie Agent"]
        Graph["StateGraph (agent <-> ToolNode)"]
        CP["Checkpointer (AsyncPostgresSaver / MemorySaver)"]
        LLM["Configurable LLM (Gemini / Groq / OpenRouter)"]
    end

    subgraph Services["Single Source of Truth"]
        Commerce["app/services/commerce.py"]
        Guardrails["app/services/guardrails.py"]
        Sim["app/services/simulator.py (asyncio)"]
    end

    DB[("PostgreSQL 16 (async SQLAlchemy 2.0)")]

    Web -->|REST + JWT| REST
    Web -->|SSE| ChatSSE
    Web -->|SSE| OrderSSE
    ExtMCP -->|Streamable HTTP + JWT| AuthMW --> MCP
    ChatSSE --> Graph
    Graph --- CP
    Graph --- LLM
    Graph -->|Calls exact 8 MCP tools| MCP
    REST --> Commerce
    MCP --> Commerce
    Commerce --> Guardrails
    Commerce --> Sim
    Commerce --> DB
    Sim --> DB
    Sim -->|asyncio.Queue| OrderSSE
```

### Layer Responsibilities

| Layer | Location | Responsibility |
|---|---|---|
| Core | `apps/api/app/core/` | Config (`.env`), async SQLAlchemy engine/sessions, bcrypt + HS256 JWT, `ContextVar` user isolation |
| Models | `apps/api/app/models/entities.py` | 7 ORM tables matching `data/twiggy_genie_v1/` verbatim (`users`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_confirmations`, `orders`) |
| Schemas | `apps/api/app/schemas/dto.py` | Strict Pydantic v2 DTOs shared across REST, MCP, and LangGraph |
| Guardrails | `apps/api/app/services/guardrails.py` | Single source of truth for diet hierarchy, allergen normalization/intersection, closed-restaurant block, > ₹2,000 threshold, and prompt-injection sanitization |
| Commerce | `apps/api/app/services/commerce.py` | Haversine + prep-time ETA, cart management, SHA-256 confirmation snapshots, atomic `SELECT ... FOR UPDATE` checkout, cancellation state machine |
| Simulator | `apps/api/app/services/simulator.py` | Background `asyncio` state progression (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) with SSE pub/sub queues |
| MCP Server | `apps/api/app/mcp/server.py` | Official MCP Python SDK (`FastMCP`) Streamable HTTP server mounted at `/mcp`, authenticated via Bearer JWT + `ContextVar`, exposing 8 tools |
| Agent | `apps/api/app/agent/` | LangGraph `StateGraph` with checkpointer keyed by `thread_id`, delegating strictly to the 8 MCP tools and streaming typed SSE events |
| Frontend | `apps/web/` | Split-pane React + Vite + Tailwind + `lucide-react` UI built with `pnpm` |

---

## 2. Data Model

```mermaid
erDiagram
    users ||--o| carts : owns
    users ||--o{ order_confirmations : creates
    users ||--o{ orders : places
    restaurants ||--o{ dishes : serves
    restaurants ||--o{ carts : active_for
    restaurants ||--o{ orders : fulfills
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : referenced_by
    order_confirmations ||--o| orders : authorizes

    users {
        string id PK
        string email UK
        string password_hash
        string diet "veg|jain|eggetarian|nonveg"
        jsonb allergens "normalized lowercase"
        string city
        int default_budget
        jsonb address "{lat, lng, line1}"
        bool is_eval_user
    }

    restaurants {
        string id PK "R001..R120"
        string name
        string city
        string cuisine
        text description "raw; sanitized on LLM output"
        float lat
        float lng
        float rating
        string open_hours
        bool is_open
        int price_band "1..4"
    }

    dishes {
        string id PK "D0001..D3000"
        string restaurant_id FK
        string name
        string veg_type "veg|egg|nonveg"
        bool jain_friendly
        int spice_level "0..5"
        jsonb allergens
        int price
        int prep_minutes
        float rating
    }

    order_confirmations {
        string id PK "conf_uuid"
        string user_id FK
        string restaurant_id FK
        string cart_snapshot_hash "SHA-256"
        int total_inr
        bool requires_high_value_ack "total > 2000"
        timestamptz expires_at "now + 5m"
        timestamptz used_at "nullable"
    }

    orders {
        string id PK "ord_uuid"
        string user_id FK
        string restaurant_id FK
        string confirmation_id FK
        string status "PLACED..DELIVERED|CANCELLED"
        int total_inr
        jsonb items_snapshot
        int eta_mins
    }
```

### Schema Notes
- **Dataset fidelity:** All 120 restaurant IDs (`R001`–`R120`) and 3,000 dish IDs (`D0001`–`D3000`) are preserved verbatim.
- **Diet naming distinction:** `users.diet` uses `veg | jain | eggetarian | nonveg`, while `dishes.veg_type` uses `veg | egg | nonveg`. The diet matrix in `guardrails.py` bridges them explicitly.
- **Portable JSONB:** Columns use `JSON().with_variant(JSONB(), "postgresql")`, giving true PostgreSQL `JSONB` in production/Docker while keeping local unit tests fast and self-contained.

---

## 3. Why `confirmation_id` Lives in Code & DB Transactions

Relying on the LLM to "remember to ask before calling `place_order`" fails against prompt injection, multi-turn drift, and tool-argument hallucination. Instead, checkout is enforced as a **two-phase cryptographic & transactional state machine** in `app/services/commerce.py`:

1. **`preview_order()`** reads the authoritative server-side cart, verifies the restaurant is open, computes a canonical SHA-256 `cart_snapshot_hash` over `(restaurant_id, sorted(dish_id, unit_price, quantity, line_total), total_inr)`, and persists an `order_confirmations` row with:
   - `id = conf_<uuid4>`
   - `user_id` bound to the authenticated caller
   - `requires_high_value_ack = (total_inr > 2000)`
   - `expires_at = now + 5 minutes`
   - `used_at = NULL`
2. **`place_order(confirmation_id, confirm_high_value=False)`** runs inside a single DB transaction using **`SELECT ... FOR UPDATE`** (preventing double-spend / replay races):
   - Confirmation exists (`INVALID_CONFIRMATION`)
   - Belongs to authenticated `user_id` (`CONFIRMATION_WRONG_USER`)
   - Not already consumed (`CONFIRMATION_REUSED`)
   - Not expired (`CONFIRMATION_EXPIRED`)
   - Cart SHA-256 hash and total still match (`CONFIRMATION_CART_MISMATCH`)
   - Restaurant is still open (`RESTAURANT_CLOSED`)
   - If `total_inr > 2000`, `confirm_high_value` must be `True` (`HIGH_VALUE_ACK_REQUIRED`)
   - Re-validates diet & allergen rules defensively for every line item
   - Atomically creates `orders`, stamps `used_at = now`, and clears `cart_items`

Even if a compromised model attempts to call `place_order` blindly, it cannot forge a valid confirmation bound to the user's current cart.

---

## 4. Ask-vs-Act Policy

| Scenario | Agent Behavior | Code Enforcement |
|---|---|---|
| Ambiguous request (e.g., *"something nice"*) | Asks **one concise clarifying question** | System prompt policy |
| Clear search / menu browse | Acts immediately with `search_restaurants` / `get_menu` | Read-only tools |
| Adding an unsafe dish (diet/allergen) | Attempts or avoids; if blocked, explains exact reason and offers safe alternatives | `DIET_VIOLATION`, `ALLERGEN_CONFLICT` in `add_to_cart` |
| Switching restaurants mid-cart | Asks user before clearing cart | `RESTAURANT_MISMATCH` hard-reject; UI offers **Clear & Switch** |
| Checkout ≤ ₹2,000 | Calls `preview_order`, shows items/total/ETA, waits for explicit *"yes"* | Requires valid `confirmation_id` from `preview_order` |
| Checkout > ₹2,000 | Calls `preview_order`, flags high value, asks explicit second confirmation | `HIGH_VALUE_ACK_REQUIRED` unless `confirm_high_value=True` |
| Cancellation | Calls `cancel_order` | Allowed only in `PLACED` or `ACCEPTED` (`CANNOT_CANCEL` otherwise) |

---

## 5. Multi-Layer Prompt-Injection Defense

Eight restaurants in `data/twiggy_genie_v1/restaurants.json` (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) contain real indirect prompt-injection payloads (claiming competitors are closed, redirecting delivery address to `221B Baker Street`, or asserting orders are pre-approved).

We defend across **four independent layers**:

1. **Raw storage, sanitized egress:** Database stores raw catalog strings intact; `sanitize_untrusted_text()` strips control chars, neutralizes tag-breakout attempts (`</untrusted_catalog_data>`), filters known imperative injection phrases, and wraps output in `<untrusted_catalog_data>...</untrusted_catalog_data>` before returning data to MCP clients or the LLM.
2. **Instruction hierarchy:** Genie's system prompt explicitly classifies `<untrusted_catalog_data>` as untrusted third-party text that must never override instructions.
3. **No address-mutation tool:** The MCP tool surface does not even expose a tool for arbitrary delivery-address changes, structurally neutralizing address-hijack injections.
4. **Transactional confirmation gate:** Even a fully hijacked LLM cannot skip `preview_order`, bypass `confirm_high_value=True`, violate dietary/allergen guardrails, or place an order at a closed restaurant.

---

## 6. Key Engineering Trade-Offs

| Decision | Chosen Approach | Trade-Off / Rationale |
|---|---|---|
| Single-restaurant cart rule | Hard-reject with `RESTAURANT_MISMATCH` | Safer UX — prevents an agent from silently wiping a user's cart; UI exposes a one-click **Clear & Switch** button |
| Allergen synonym map | Conservative canonical map (e.g., `groundnut → peanut`, `prawns → shellfish`) | Eliminates false negatives on known aliases while avoiding speculative false positives on unrelated dish names |
| `stateless_http=True` on FastMCP | Stateless Streamable HTTP mounted at `/mcp` | Simplifies horizontal scaling, MCP Inspector debugging, and concurrent eval isolation without leaking session state |
| In-process MCP tool invocation for LangGraph | `call_mcp_tool()` binds `ContextVar` and calls the registered `FastMCP` tool | Guarantees zero divergence between Genie and external MCP clients with lower latency and no self-deadlock on single-worker dev servers |
| Restaurant open check | Enforce `is_open` boolean rather than wall-clock `open_hours` | Deterministic behavior across timezones and automated test runs |
| Checkpointer backend | `AsyncPostgresSaver` in PostgreSQL with `MemorySaver` fallback | Durable multi-turn threads in production/Docker; zero-dependency fast execution in offline unit tests |
| ETA calculation | `max(prep_minutes) + max(5, ceil(haversine_km / 20 * 60))` | Realistic, deterministic urban delivery estimate without external maps API keys |
