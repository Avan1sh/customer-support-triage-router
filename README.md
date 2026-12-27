# Customer Support Triage & Resolution Router

An AI-powered system that reads incoming customer-support tickets and automatically
**classifies**, **prioritizes**, **summarizes**, and **routes** them to the right team —
built with LangChain on top of Groq-hosted LLMs.

![Python](https://img.shields.io/badge/Python-3.13-blue)
![LangChain](https://img.shields.io/badge/LangChain-LCEL-green)
![LLM](https://img.shields.io/badge/LLM-Groq%20(GPT--OSS%20120B)-orange)
![Status](https://img.shields.io/badge/status-in%20development-yellow)

---

## Why this exists

Support teams waste hours manually tagging, prioritizing, and routing tickets.
This system automates that triage layer so human agents spend time *resolving*
issues, not sorting them — the same pattern used by Zendesk AI, Intercom Fin, and
Salesforce Einstein.

---

## Features

| Capability | Status |
|---|---|
| Classify ticket category (Billing / Technical / Account / Feature Request / Complaint) | ✅ |
| Detect priority / urgency (Low → Critical) | ✅ |
| One-sentence issue summary | ✅ |
| Validated, typed output (Pydantic schema, not fragile strings) | ✅ |
| Deterministic routing to team + SLA assignment | ✅ |
| Auto-escalation of Critical tickets | ✅ |
| Single LCEL pipeline (`prompt | model | route`) | ✅ |
| Concurrent processing via `.batch()` | ✅ |
| Few-shot prompting for edge-case accuracy | ✅ |
| Embeddings + semantic similarity (MiniLM on ONNX Runtime) | ✅ |
| Ticket history & persistence (SQLAlchemy on SQLite or Postgres) | ✅ |
| Search for similar past tickets in the same database (pgvector on Postgres) | ✅ |
| RAG-augmented triage (retrieve precedent → ground the decision) | ✅ |
| Tickets are kept, marked "Needs sorting", when the AI is unavailable | ✅ |
| LangGraph stateful workflow (nodes + edges + state) | ✅ |
| Escalation detector + conditional branch (senior queue, tighter SLA) | ✅ |
| Response-drafting agent (RAG + generative, with human-review skip) | ✅ |
| Agent workspace: sign-in, reviewed replies, status, reassignment, SLA countdowns, history | ✅ |
| Agent corrections feed back into the precedent used for triage | ✅ |
| FastAPI service for tickets, replies and analytics | ✅ |
| Analytics endpoint (SQL GROUP BY: by priority/category/status/team) | ✅ |
| Routers + dependency injection + input guardrails + auto OpenAPI docs | ✅ |
| Observability: structured JSON logs, request middleware, LangSmith-ready | ✅ |
| Per-ticket cost + latency capture (token accounting across the graph) | ✅ |
| Evaluation harness: golden set, accuracy, per-class P/R/F1, confusion matrix | ✅ |
| Dockerized: one-command `docker compose up`, persistent volume, healthcheck | ✅ |
| Ready for Render + Neon: one service for the API and the agent workspace | ✅ |
| E-commerce storefront (React + Vite + Tailwind) with "Raise a query" | ✅ |
| Store chatbot: answers from help text + live products, or collects the details of a problem and writes the ticket | ✅ |
| One chat makes one ticket, with the whole conversation for the agent | ✅ |
| Scripted customers that test the chatbot against the real AI | ✅ |
| Rate limits on the public endpoints | ✅ |
| Email the customer: confirmation, then the agent-approved reply (Gmail SMTP or Brevo) | ✅ |

---

## Architecture (current)

```mermaid
flowchart TD
    UI["Storefront (React + Vite)"] -->|POST /tickets| API["FastAPI service"]
    API --> T["triage (RAG)"]
    API --> E["escalation check"]
    T <-->|retrieve precedent| DB[("SQLite or Postgres<br/>tickets + embeddings")]
    T --> R["route to team + SLA<br/>(senior queue if escalated)"]
    E --> R
    R --> P["persist"]
    P -->|save and index| DB
    P -->|background| D["AI draft reply<br/>(skipped if escalated)"]
    P -->|background| ACK["Email: query registered"]
    D --> DB
    DB <--> W["Agent workspace (sign-in)"]
    W -->|agent approves| MAIL["Email: reply"]
```

Triage and the escalation check run in parallel. The customer gets their
confirmation as soon as the ticket is saved; drafting happens afterwards.

The LangGraph workflow in `app/graph.py` orchestrates the flow; the API invokes
it via `app/observability/runner.py::run_triage()`, which adds latency and
token-cost logging.

---

## Tech stack

- **Python 3.13**
- **LangChain** (LCEL) + **langchain-groq**
- **Groq** (GPT-OSS 120B) — fast, free-tier LLM inference with JSON schemas
- **Pydantic v2** — typed schemas & validation
- **ONNX Runtime** (`all-MiniLM-L6-v2`) — local embeddings, no PyTorch
- **SQLAlchemy 2.0** on **SQLite** (local) or **Postgres + pgvector** (hosted) — tickets and their embeddings
- **FastAPI** + **Uvicorn** — HTTP service
- **React** + **Vite** + **Tailwind CSS** — e-commerce storefront client
- **smtplib** (Gmail SMTP) or **Brevo's API** — customer email notifications
- **Docker** + **docker-compose** — containerized, one-command deploy

---

## Project structure

```
app/
├── config.py        # env loading + key check (once)
├── llm.py           # model factory — the only place that builds the LLM client
├── chat.py          # customer chatbot
├── knowledge.py     # what the chatbot knows: help text + live products
├── auth.py          # agent accounts + sign-in sessions
├── schemas.py       # Pydantic contracts: Category, Priority, TicketTriage, RoutedTicket
├── triage.py        # triage_chain: prompt | structured model (few-shot)
├── routing.py       # deterministic team + SLA rules (no LLM)
├── pipeline.py      # full chain: triage | route
├── embeddings.py    # embedding model factory (MiniLM on ONNX)
├── precedent.py     # finds similar past tickets in the ticket database
├── rag.py           # RAG-augmented triage chain (retrieve → augment → generate)
├── escalation.py    # cheap LLM detector for senior-human escalation signals
├── draft.py         # response-drafting chain (RAG + generative, temp=0.3)
├── graph.py         # LangGraph workflow: triage + escalation (parallel) → route → persist
├── service.py       # process_ticket(): pre-LangGraph orchestrator (now superseded by graph.py)
├── db/
│   ├── models.py        # SQLAlchemy ORM: Ticket, TicketEmbedding, TicketEvent, Agent, AgentSession
│   ├── session.py       # engine + SessionLocal + init_db (also upgrades older databases)
│   └── repository.py    # TicketRepository — the only SQL-speaking code (+ analytics)
├── api/
│   ├── main.py          # FastAPI app (thin): lifespan + middleware + include_router
│   ├── schemas.py       # API DTOs: TicketRequest/Response, TicketDetail, ...
│   ├── dependencies.py  # repository + current_agent (dependency injection)
│   ├── rate_limit.py    # per-visitor limits on the public endpoints
│   ├── web.py           # serves the built agent workspace
│   └── routers/
│       ├── health.py    # GET /health
│       ├── auth.py      # agent sign-in and sign-out
│       ├── tickets.py   # create, list, update, draft, reply
│       └── analytics.py # GET /analytics
├── observability/
│   ├── logger.py        # structured JSON logging
│   ├── tracing.py       # LangSmith tracing status
│   └── runner.py        # run_triage() + run_draft(), with latency + token-cost logging
└── eval/
    ├── harness.py       # golden-set load + accuracy / P-R-F1 / confusion matrix
    └── chat_scenarios.py # plays the scripted customers and checks the result
data/eval/golden_set.jsonl  # 18 human-labeled tickets (ground truth)
data/eval/chat_scenarios.jsonl  # 30 scripted customers for the chatbot
scripts/run_eval.py         # CLI: prints the triage scorecard
scripts/run_chat_eval.py    # CLI: plays the scripted chats with the real AI
scripts/create_agent.py     # CLI: adds an agent who can sign in
tests/                      # pytest suite (no LLM calls, no network)
Dockerfile                  # workspace build, layer-cached deps, baked model, non-root
render.yaml                 # hosting on Render, see docs/DEPLOY.md
docker-compose.yml          # one-command run + persistent volume + healthcheck
.dockerignore               # keeps .venv/secrets/local DBs out of the image
store/                      # e-commerce storefront (React + Vite + Tailwind)
├── src/App.jsx             # the store + "Raise a query" modal (calls /api/tickets)
├── src/Workspace.jsx       # agents: ticket list + TicketPanel.jsx
├── src/Dashboard.jsx       # agents: live KPIs and charts
└── vite.config.js          # dev server + /api proxy to the backend (no CORS in dev)
app/notifications/email.py  # customer email (Brevo or SMTP; dry-run without credentials)
experiments/         # learning scripts (Modules 1–9)
run_triage.py        # demo: triage only
run_pipeline.py      # demo: triage + routing (batched)
```

---

## Setup

```powershell
# 1. Create & activate a virtual environment (Python 3.13)
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt

# 3. Add your Groq API key
Copy-Item .env.example .env
notepad .env          # paste your key from https://console.groq.com/keys
```

## Usage

### CLI demo

```powershell
python run_pipeline.py
```

```
[High    ] Billing         -> Billing Team                 (SLA 4h)
[Critical] Technical       -> Technical Support (Escalation) (SLA 1h)
...
```

### Run the API

```powershell
$env:PYTHONPATH="."
python -m uvicorn app.api.main:app
# interactive Swagger UI at http://127.0.0.1:8000/docs
```

| Method | Path | Description |
|---|---|---|
| `POST` | `/tickets` | Triage, route and save a ticket |
| `POST` | `/chat` | Chatbot reply to a conversation; says if a person is needed |
| `GET` | `/health` | Liveness probe |
| `POST` | `/auth/login`, `/auth/logout` | Agent sign-in and sign-out |
| `GET` | `/tickets` 🔒 | List tickets (`?status=&priority=&team=&search=&limit=&offset=`) |
| `GET` | `/tickets/{id}` 🔒 | One ticket with its draft and history |
| `PATCH` | `/tickets/{id}` 🔒 | Change status, priority, category, team or assignee |
| `POST` | `/tickets/{id}/draft` 🔒 | Write a new AI draft |
| `POST` | `/tickets/{id}/reply` 🔒 | Email the customer an approved reply |
| `GET` | `/analytics` 🔒 | Aggregate counts by priority/category/status/team |

🔒 needs a signed-in agent.

```bash
curl -X POST http://127.0.0.1:8000/tickets \
  -H "Content-Type: application/json" \
  -d '{"text": "I was double-charged and want a refund."}'
```

### Run with Docker (one command)

```bash
docker compose up --build        # builds image + starts the API
# API at http://localhost:8001  (host port 8001 -> container 8000)
docker compose down              # stop (keeps data in the named volume)
docker compose down -v           # stop and wipe the volume
```

The image bakes in the embedding model (works offline); the Groq key is injected
at runtime from `.env` (never baked in); tickets persist in a named volume. The same
container serves the agent workspace at http://localhost:8001/workspace.

### Put it online

[docs/DEPLOY.md](docs/DEPLOY.md) has the steps for Render's free plan with a Neon
database, and for connecting VampGen's chat window.

### Run the storefront (React + Vite + Tailwind)

```powershell
cd store
npm install
npm run dev        # opens http://localhost:5173
```

A demo e-commerce site with a "Raise a query" form. The Vite dev server proxies
`/api/*` to the backend (set `VITE_API_TARGET`, default `http://localhost:8001`),
so submitting a query triages it live, shows the result, and emails the customer.

> On Windows, if the project folder contains spaces or `&`, `npm run dev` can
> break — run `node node_modules/vite/bin/vite.js` instead, or use a hyphenated
> folder name (as a cloned GitHub repo would have).

### Chatbot

`POST /chat` takes the conversation so far and returns the reply:

```bash
curl -X POST http://127.0.0.1:8000/chat -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Can I return a dress?"}]}'
# {"reply": "...", "asking_for": null, "ticket": null, "needs_human": false}
```

It answers from `data/knowledge/vampgen.md` and the products at `STORE_PRODUCTS_URL`.
**The help text is a copy of VampGen's help pages, so change both together.** The bot
can't see orders or accounts.

When a customer reports a problem, the bot asks for what the team needs, one detail at
a time (`_NEEDED` in `app/chat.py` lists them per kind of problem). `asking_for` names
the detail it wants next. Once nothing is missing, or the customer asks for a person,
`ticket` holds the text of a ticket and the email address, if the customer gave one:

1. Show `ticket.text` to the customer and ask for an email address.
2. When they confirm, send `text`, `email`, `messages` (the conversation) and `chat_id`
   (a random UUID for this chat) to `POST /tickets`. Sending a chat twice returns the
   same ticket.
3. Use a new `chat_id` for whatever they ask next.

Test the bot against the real AI after every change to its instructions or model. This
takes about 70 requests, most of a day on Groq's free plan, and a live service with the
same Groq account shares that limit:

```bash
python -m scripts.run_chat_eval
```

### Agent workspace

Create an agent, then sign in at http://localhost:5173/workspace:

```powershell
python -m scripts.create_agent you@example.com "Your Name"
# with Docker:
docker compose exec api python -m scripts.create_agent you@example.com "Your Name"
```

Run it again with the same email to reset the password. Set `COOKIE_SECURE=true`
in `.env` once the site is served over HTTPS.

### Email notifications

Set Gmail SMTP or a Brevo key in `.env` (see `.env.example`). With neither, the app
runs in dry-run (composes + logs the email, never sends).

### Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

They run on SQLite. To run them on Postgres too, set `TEST_DATABASE_URL` to an empty
database with pgvector; the tests delete everything in it.

### Evaluation

```powershell
$env:PYTHONPATH="."; python scripts\run_eval.py
```

Triage is measured against a human-labeled golden set (`data/eval/golden_set.jsonl`):

```
== ACCURACY ==
  Category            :  94.4%
  Priority (exact)    :  66.7%
  Priority (within 1) : 100.0%   (priority is ordinal + subjective)
```

These figures were measured with Llama 3.3 70B, which Groq has since retired. Run
the eval again to get them for the current model.

Reports per-category precision/recall/F1 and a confusion matrix so prompt/model
changes can be evaluated as a measurable regression test, not a guess.

---

## Documentation

- [Go live on Render](docs/DEPLOY.md)
- [System design & scaling](docs/SYSTEM_DESIGN.md) — architecture, trade-offs, scaling to 10k tickets/min

## Screenshots

<!-- Capture these from the running app and drop them in docs/screenshots/ —
     they'll render here automatically once committed:
![Storefront — raise a query](docs/screenshots/store.png)
![Interactive API docs (Swagger)](docs/screenshots/swagger.png)
![Evaluation scorecard](docs/screenshots/eval.png)
-->

Run the storefront (`npm run dev` in `store/`) and the API to see the live
triage flow, or open the auto-generated API docs at `/docs`.

---

## License

[MIT](LICENSE)

---

*Built as a hands-on study of production LLM application engineering.*
