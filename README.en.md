# LifeMind

[中文](README.md) | **English**

Schedules, todos, memos, bills and health records, all inside a single chat window. Say one sentence and it's recorded; ask later and it answers.

The chat is only the entrance. The actual data lives in MySQL, across five business microservices. The model does one thing — turn natural language into a tool call — and you confirm before anything is written.

<sub>Java 21 · Spring Boot 3.2 · Spring Cloud 2023 · Vue 3 · FastAPI · LangGraph · MySQL 8 · PostgreSQL · Milvus · Redis · RocketMQ</sub>

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Getting started](#getting-started)
- [Layout](#layout)
- [Conventions you need to know](#conventions-you-need-to-know)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)

## What it does

| Area | You say | It does |
|---|---|---|
| Schedule | Project review at 3pm tomorrow, remind me half an hour early | Creates the event *and* the reminder — two tool calls, two confirmation cards |
| Recurring events | Running at 7am every Mon/Wed/Fri | Creates the recurrence rule; rescheduling affects only future occurrences, and deletion can target one occurrence or the series |
| Todos | I need to finish the API docs this week, by Thursday | Creates the todo, files it under this week, and surfaces it in notifications once overdue |
| Memos | Note this: meeting room code 8021 | One line into the database, keyword-searchable later |
| Bills | Lunch 32, Alipay | Logs the expense and categorises it; monthly totals, subscription renewal reminders and low-balance alerts |
| Health | Weighed 71.2 today, slept six and a half hours | Two records — one weight, one sleep — with weekly trends |
| Knowledge base | (after uploading a PDF) What does this contract say about penalties? | Retrieves from this conversation's own knowledge base and answers with citations |
| Web search | Check tomorrow's weather in Hangzhou | Searched only when external information is actually needed, not on every turn |

In plain chat mode no tools are bound at all; it just talks. Work mode is what runs the "classify → plan → execute → confirm" loop.

## How it works

One turn passes through **18 LangGraph nodes**. The spine:

```
gate → planner → assemble → llm_node ⇄ approval_gate / run_tool → check_step → finalize → responder
```

| Phase | Node | What it does |
|---|---|---|
| Entry | `save_human_session_memory` | Persists the user message |
| | `generate_task_bind_id` | Assigns a task id to this turn; every later tool call hangs off it |
| | `load_plugin_context` | Loads enabled plugins and their prompts. Runs once per turn, no caching |
| Routing | `gate` | A small model classifies intent: `0` violation / `1` plain chat / `2` do work |
| | `violation_reply` | Separate exit for `0`; nothing downstream runs |
| Context | `relevant_user_memories` | Pulls cross-conversation user memories from the PG store |
| | `context_build` | Renders the system prompt. If the user explicitly chose plain chat mode, it branches to `responder` here and never enters the task chain |
| Planning | `planner` | Turns one sentence into an ordered task list; if nothing can be planned it sets `type` back to `1` |
| | `assemble` | Picks the next pending task and assembles the context the execution model needs |
| Execution | `llm_node` | The execution model: emits tool calls, or wraps up with an answer |
| | `approval_gate` | Write operations `interrupt` here and wait for the user to click |
| | `run_tool` | Calls the tool for real, writes the result back as a `ToolMessage`, returns to `llm_node` |
| Convergence | `check_step` | More tasks → back to `assemble`; none left → `finalize` |
| Wrap-up | `finalize` → `responder` | Composes the reply; `responder` has no tools bound |
| Persistence | `save_ai_session_memory` → `compress_conversation` | Stores the reply; compresses history when it gets long |

Two side paths: `interrupt_graph_node` handles a user stop, skipping the normal chain so only the interrupted turn is persisted; `gate` sends violations straight to `violation_reply`.

**46 tools, packaged by plugin** (schedule 21, bill 21, health 4), aggregated in `PLUGIN_TOOLS`. A plugin the user hasn't enabled doesn't even have its tool descriptions in the prompt — not "the model is asked to refrain", but "the model cannot see them".

**Writes go through a confirmation card.** Tools that create events, modify bills or delete records are interrupted at `approval_gate`; the frontend shows a card, and only after a click does `run_tool` run. The card is rendered from a lookup by id, not from the raw arguments — arguments can be rewritten by the model, the row in the database cannot.

**Knowledge base retrieval is closed within a conversation.** Uploaded files are parsed, chunked and embedded into Milvus; retrieval does vector recall then local reranking with `bge-reranker-v2-m3`. Visibility is gated by `State.kb_context`: a conversation without a knowledge base gets "not linked", not an empty context — an empty string is an invitation for the model to invent content.

## Architecture

```
browser ──► nginx :8088
             ├── /       → static files from dist (served directly)
             ├── /minio  → MinIO :9000 (avatars, feedback screenshots)
             └── /api    → gateway :8001
                             ├─ validates JWT, injects LifeMind-User-Id / -Roles / -Scopes
                             └─ lb:// ──┬─► account  :8002
                                        ├─► message  :8003
                                        ├─► schedule :8005
                                        ├─► health   :8006
                                        ├─► bill     :8007
                                        └─► agent    :8004

agent :8004 ──┬─► MySQL (conversations, messages, knowledge base metadata)
              ├─► PostgreSQL (LangGraph checkpoints and store)
              ├─► Milvus (vectors)
              ├─► Redis (stop signals)
              ├─► Ollama / DeepSeek (models)
              └─► calls schedule / account / health / bill directly (identity headers passed through, bypassing the gateway)
```

| Module | Port | Stack | Responsibility |
|---|---|---|---|
| `life-mind-gateway` | 8001 | Spring Cloud Gateway | The only entry point. Validates JWT and injects `LifeMind-User-Id` / `-User-Roles` / `-User-Scopes` downstream |
| `life-mind-account` | 8002 | Spring Boot 3 + MyBatis-Plus | Accounts, login, plugin toggles, plugin prompts |
| `life-mind-message` | 8003 | Spring Boot 3 + RocketMQ | Notifications, scheduled reminder delivery, feedback |
| `life-mind-agent` | 8004 | FastAPI + LangGraph | Conversation orchestration, tool calls, RAG, session memory |
| `life-mind-schedule` | 8005 | Spring Boot 3 + RocketMQ | Events, todos, recurrence rules, reminders |
| `life-mind-health` | 8006 | Spring Boot 3 | Health records, mood journal |
| `life-mind-bill` | 8007 | Spring Boot 3 | Bills, subscriptions, low-balance alerts |
| `life-mind-web` | 8088 | Vue 3 + Vite (build only) | Chat + workspace panels; the bundle is served by nginx |

Middleware: Nacos, MySQL 8, Redis, Milvus, PostgreSQL, RocketMQ, MinIO, Ollama.

The two blocks above are the text version. For the diagram, the repo root has a single page: **[`LifeMind-系统全景.html`](LifeMind-系统全景.html)** — project structure on one side, the 18-node agent workflow on the other. Open it directly; it works offline and follows the system dark mode.

## Getting started

The whole chain is: **start middleware → create 7 databases → write 8 yaml files into Nacos → start 6 jars and `run.py` → `npm run dev`**. The five sections below follow that order, each ending with the step's usual trap.

### 1. Middleware

Start everything on its default port: MySQL `3306`, Redis `6379`, PostgreSQL `5432`, Milvus `19530`, RocketMQ `9876`, MinIO `9000`, Ollama `11434`.

Nacos runs on **18848** throughout this project (not 8848) — both the Java services and the agent point at it; the agent's address lives in `life-mind-agent/.env` as `NACOS_SERVER`.

### 2. Create the databases

```sql
CREATE DATABASE life_mind_account  DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_agent    DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_message  DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_schedule DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_health   DEFAULT CHARSET utf8mb4;
CREATE DATABASE life_mind_bill     DEFAULT CHARSET utf8mb4;

-- agent session memory lives in PostgreSQL, not MySQL
CREATE DATABASE life_mind_agent_memory;
```

Then run the schema scripts:

- `create_*.sql` under `life-mind-account/src/main/resources/db/` (users, identities, permissions, plugins)
- `life-mind-account/sql/plugin_prompt.sql` (plugin prompt seed data)
- `knowledge_base.sql`, `create_agent_task.sql` and the rest under `life-mind-agent/sql/`

Milvus needs a database named `life_mind` first; vector dimension is `2560`, matching the embedding model.

> **Gap**: the DDL for 12 tables across `schedule` / `health` / `bill` / `message` is **not version-controlled**. The entity classes' `@TableName` annotations are the source of truth for now, so setting up on another machine means deriving the DDL from them.

### 3. Nacos configuration

Business configuration is **not in this repository**. Everything is pulled from Nacos under the `LIFE_MIND_CONFIG` group:

| dataId | Purpose |
|---|---|
| `redis.yaml` | Redis connection |
| `jwt_key.yaml` | JWT signing key |
| `gateway.yaml` | Route table (all `lb://` via service discovery), CORS |
| `account.yaml` | Account DB, plugin configuration |
| `message.yaml` | Message DB, RocketMQ |
| `schedule.yaml` | Schedule DB, RocketMQ |
| `health.yaml` | Health DB |
| `bill.yaml` | Bill DB, MQ, encryption keys |

The agent has its own `agent.yaml` (group set by `NACOS_GROUP` in `.env`), covering model endpoints, database URLs and RAG parameters. Every configurable field is listed in `life-mind-agent/app/core/settings.py`, each with a default and a comment.

Service discovery uses the `LIFE_MIND_GROUP` group; every service registers with `ephemeral: true`.

> Each module's `application.yaml` in this repo holds only the service name and the Nacos address — **no business configuration at all**. This is the step most often missed when moving machines, and it fails in a misleading way: the service starts fine, then cannot reach its database.

### 4. Backend

```bash
# six Java services, each packaged separately
mvn -f life-mind-account/pom.xml clean package -DskipTests
java -jar life-mind-account/target/life-mind-account-0.0.1-SNAPSHOT.jar
# the other five follow the same pattern: gateway / message / schedule / health / bill
```

The agent must not be started with `uvicorn main:app`:

```bash
cd life-mind-agent
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows
# .venv/bin/pip install -r requirements.txt     # macOS / Linux

# Windows requires these variables: register address, group, offline mode
$env:NACOS_GROUP='LIFE_MIND_GROUP'
$env:NACOS_REGISTER_IP='127.0.0.1'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'

.venv/Scripts/python run.py
```

> `run.py` switches the event loop to `SelectorEventLoop`. The default Proactor loop on Windows makes psycopg3 refuse to connect outright with `Psycopg cannot use the 'ProactorEventLoop'` — and it throws while the checkpoint saver is being constructed, too late to patch in the lifespan.

Java services take 30–60 seconds to register with Nacos; the gateway returns 503 during that window. That is not a misconfiguration.

### 5. Frontend

```bash
cd life-mind-web
npm install
npm run dev
```

`npm run dev` does three things: `vite build` into `dist` → sync the output to nginx's static root → start nginx (8088). There is **no Vite dev server in between**; the browser gets exactly the files you would deploy, so "works in dev, white screen after build" cannot happen.

The trade-off is that code changes require a rebuild: Ctrl+C, then `npm run dev` again. To restart only nginx without rebuilding, use `npm run serve`.

nginx is a **required component** here, not optional — it is both the static server and the only reverse proxy (`/api` → gateway, `/minio` → MinIO). If it is missing, the script fails loudly and lists the three places you can put it rather than silently degrading.

Open **http://localhost:8088**.

> If the project path contains non-ASCII characters (on the dev machine it is `桌面\勿动\LifeMind`), nginx cannot open files there — it uses the ANSI Win32 API internally. The script automatically relocates the executable and the static root under `%LOCALAPPDATA%\life-mind-web\` before starting.

## Layout

```
life-mind-gateway/    # Gateway: routing, JWT, identity injection
life-mind-account/    # Accounts and plugin configuration
life-mind-message/    # Notifications and reminder delivery
life-mind-agent/      # Python: LangGraph orchestration + RAG
  app/agent/          #   graph definition, nodes, tool assembly
  app/agent/tools/    #   tool implementations by plugin (schedule / bill / health)
  app/rag/            #   memory (session memory) + kb (session knowledge base)
  app/client/         #   HTTP clients for direct calls to business services
  sql/                #   schema scripts
life-mind-schedule/   # Events and todos
life-mind-health/     # Health
life-mind-bill/       # Bills
life-mind-web/        # Frontend
  src/views/          #   AppShell / SessionRail / ChatColumn / PanelHost
  src/plugins/        #   plugin panels: schedule / bill / health / kb
  src/core/           #   store, viewport, plugin-registry
  nginx/              #   nginx config template
  scripts/serve.mjs   #   build + start nginx
```

## Conventions you need to know

**Identity headers are injected by the gateway and nowhere else.** The frontend never sends `userId`; downstream services always read `LifeMind-User-Id` as injected by the gateway and reject any `userId` in the request body. When the agent calls business services directly it does not mint its own identity — it passes through the headers the gateway already validated. An early version hardcoded roles as `user/read`, which amounts to the agent handing itself a pass.

**Routes are always `lb://`.** Hardcoded IPs drift onto unreachable subnets under multi-NIC or VPN setups — this project has drifted onto `100.78.x.x` in practice. Single-machine deployments still register the loopback address.

**Uploads are two-phase.** The request returns as soon as the file is on disk and the row is created; the file shows up in the list immediately with status "parsing". Parsing and vectorisation run in the background, and the frontend polls until it settles. Waiting synchronously would mean two minutes of blank screen for a 10MB document.

**Size limits are a chain of three that must all agree:** nginx `client_max_body_size` 40MB > agent `KB_MAX_FILE_MB` 30MB > frontend pre-check 30MB. Miss any one and the user sees "upload failed" with no idea why.

**A conversation can be stopped mid-turn, but stopping is two-phase.** `/chat/stop` only writes a signal key to Redis; the graph picks it up at the next node boundary and routes to `interrupt_graph_node`. The frontend does not abort the SSE stream — otherwise the server keeps running while the frontend no longer knows the outcome.

**Writes require confirmation.** See `approval_gate` above. The card is rendered from a lookup by id, not by echoing the raw arguments.

**Frontend Markdown styles must be global.** Nodes rendered by `v-html` carry no `data-v` attribute, so nothing in `<style scoped>` applies — the body collapses into plain text with no paragraph spacing.

## Troubleshooting

**401 with a valid token.** Check whether the request bypasses the gateway and hits a business port directly. Ports 8005 and 8007 only accept the `LifeMind-User-Id` injected by the gateway; a direct call always fails.

**413 on large uploads.** One of the three limits is behind. Start with nginx's `client_max_body_size` (the runtime copy is `%LOCALAPPDATA%\life-mind-web\nginx\run.conf`; validate with `-t` then reload after editing).

**Agent won't start, log says `ProactorEventLoop`.** It was started with `uvicorn main:app` instead of `run.py`.

**nginx reports `CreateFile() failed`, or the homepage 500s.** The path contains non-ASCII characters. Start it via `npm run dev`; the script relocates to an ASCII path automatically.

**Refreshing a frontend route returns 403 after editing nginx.** The SPA fallback is easy to write as `try_files $uri $uri/ /index.html`, but a directory that exists without autoindex yields 403 outright. It must be `$uri`, no trailing slash.

**First knowledge base question takes nearly 10 seconds.** Reranker cold start. `retrieve_top_k` has been reduced from 40 to 12, and once warm it is sub-second.

**Ollama freezes entirely: `/api/ps` responds but `/api/chat` hangs.** The log usually shows nothing but `invalid option`. Kill the ollama process and relaunch it from the tray; don't wait for it to recover.

## Known limitations

- Single-machine deployment; no distributed locking or rate limiting for multi-instance setups
- No admin console, and none planned — this is built for personal use
- Knowledge base retrieval uses CPU-only local reranking (`bge-reranker-v2-m3`), roughly 890ms per pair on 512-token chunks
- No data export, and no way to restore deleted records
- The `kb_ask` path has no dedicated timeout; if the model stalls, it waits for the upstream timeout
- Only 27 automated tests, concentrated on Java-side recurrence expansion, notification idempotency and serialization config; the agent graph and the frontend are covered by manual regression

## License

Apache License 2.0, see [LICENSE](LICENSE).
