# LifeMind

Schedules, todos, memos, bills and health records, all inside a single chat window. Say one sentence and it's recorded; ask later and it answers.

This is not "yet another ChatGPT wrapper". The chat is only the entrance — the actual data lives in MySQL, across five business microservices. The model does one thing: turn natural language into a tool call, and you confirm before anything is written.

**[中文](README.md) | English**

## What it does

| Capability | Description |
|---|---|
| Schedule & todos | "Project review at 3pm tomorrow, remind me half an hour early" → creates the event *and* the reminder. Recurring events, rescheduling, delete one occurrence or the whole series |
| Memos | Jot down a line, search by keyword later |
| Bills | Log an expense, monthly totals, subscription renewal reminders, low-balance alerts |
| Health | Weight / sleep / exercise logging, mood journal, weekly trends |
| Per-conversation knowledge base | Upload PDF / Word / plain text, then ask questions about the content in the chat. One knowledge base per conversation |
| Web search | Triggered only when external information is needed — not on every turn |

In plain chat mode no tools are bound at all; it just talks. Work mode is what runs the "classify → plan → execute → confirm" loop.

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
              ├─► PostgreSQL (LangGraph checkpoints)
              ├─► Milvus (vectors)
              ├─► Redis (interrupt signals)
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

## Layout

```
life-mind-gateway/    # Gateway: routing, JWT, identity injection
life-mind-account/    # Accounts and plugin configuration
life-mind-message/    # Notifications and reminder delivery
life-mind-agent/      # Python: LangGraph orchestration + RAG
  app/agent/          #   graph definition and nodes
  app/rag/            #   memory (session memory) + kb (session knowledge base)
  app/service_tools/  #   tool implementations, packaged by plugin
  sql/                #   schema scripts
life-mind-schedule/   # Events and todos
life-mind-health/     # Health
life-mind-bill/       # Bills
life-mind-web/        # Frontend
```

## Requirements

- JDK 21
- Maven 3.9+
- Python 3.12+ (3.14 on the dev machine)
- Node 18+
- MySQL 8.0, Redis, Nacos 2.x, Milvus 2.x, PostgreSQL 14+, RocketMQ 4.9+, MinIO, Ollama

## Getting started

### 1. Middleware

Start everything on its default port: MySQL `3306`, Redis `6379`, PostgreSQL `5432`, Milvus `19530`, RocketMQ `9876`, MinIO `9000`, Ollama `11434`.

Nacos runs on **18848** throughout this project — both the Java services and the agent point at it (the agent's address lives in `life-mind-agent/.env` as `NACOS_SERVER`).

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

> The schemas for `schedule` / `health` / `bill` / `message` are **not version-controlled yet** — 12 tables in total. The entity classes' `@TableName` annotations are the source of truth. Setting this up on another machine means deriving the DDL from those entities. This is a known gap.

Milvus needs a database named `life_mind` first (vector dimension `2560`, matching the `qwen3-embedding:4b` embedding model).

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

Java services take 30–60 seconds to register with Nacos. On the dev machine, if `scripts/` exists at the repo root (local convenience scripts, not committed), `scripts\启动后端.cmd` brings everything up and reports status.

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

> If the project path contains non-ASCII characters (on the dev machine it is `桌面\勿动\LifeMind`), nginx cannot open files there — it uses the ANSI Win32 API internally. The script automatically relocates the executable and the static root under `%LOCALAPPDATA%\life-mind-web\` before starting. On a pure-ASCII path it runs in place without copying anything.

## Conventions you need to know

**Identity headers are injected by the gateway and nowhere else.** The frontend never sends `userId`; downstream services always read `LifeMind-User-Id` as injected by the gateway and reject any `userId` in the request body. When the agent calls business services directly it does not mint its own identity — it passes through the `LifeMind-User-Id` / `-User-Roles` / `-User-Scopes` the gateway already validated. An early version hardcoded roles as `user/read`, which amounts to the agent handing itself a pass.

**Routes are always `lb://`.** Hardcoded IPs drift onto unreachable subnets under multi-NIC or VPN setups — this project has drifted onto `100.78.x.x` in practice. Single-machine deployments still register the loopback address.

**Uploads are two-phase.** The request returns as soon as the file is on disk and the row is created; the file shows up in the list immediately with status "parsing". Parsing and vectorisation run in the background, and the frontend polls every 2s until it settles. Waiting synchronously would mean two minutes of blank screen for a 10MB document.

**Size limits are a chain of three that must all agree:** nginx `client_max_body_size` 40MB > agent `KB_MAX_FILE_MB` 30MB > frontend pre-check 30MB. Miss any one and the user sees "upload failed" with no idea why.

**A conversation can be stopped mid-turn, but stopping is two-phase.** `/chat/stop` only writes a signal key to Redis; the graph picks it up at the next node boundary and routes to `interrupt_graph_node`. The frontend does not abort the SSE stream — otherwise the server keeps running while the frontend no longer knows the outcome.

**Writes require confirmation.** Tools that create events, modify bills or delete records go through an `interrupt` that shows a confirmation card before anything hits the database. The card looks up details by id rather than echoing the raw arguments back.

## Known limitations

- Single-machine deployment; no distributed locking or rate limiting for multi-instance setups
- No admin console, and none planned — this is built for personal use
- Knowledge base retrieval uses CPU-only local reranking (`bge-reranker-v2-m3`), roughly 890ms per pair on 512-token chunks; `retrieve_top_k` has been reduced from 40 to 12
- No data export, and no way to restore deleted records
- The `kb_ask` path has no dedicated timeout; if the model stalls, it waits for the upstream timeout

## License

Apache License 2.0, see [LICENSE](LICENSE).
