# Customer Support Triage Router

This service sorts incoming support tickets with an LLM. Each ticket gets a category, a
priority, a one-sentence summary, a team and a reply deadline. A second check decides
whether a senior agent should take it.

Agents sign in to a web workspace to work the queue, correct the triage and answer
customers. The model drafts replies, and an agent has to send them.

The backend is FastAPI, LangGraph and SQLAlchemy, on SQLite or Postgres. The models run on
Groq, `openai/gpt-oss-120b` by default. The frontend is React.

## What happens to a ticket

1. `POST /tickets` checks the text (3 to 5,000 characters) and blanks out anything that
   passes as a card number.
2. Two model calls run in parallel. One triages the ticket and gets the three most similar
   past tickets as precedent. The other looks for reasons to escalate, such as anger, a
   legal threat or a customer writing in for the third time.
3. Lookup tables in `app/routing.py` turn the result into a team and a deadline.
4. The ticket is saved and the customer gets a reference number. The confirmation email
   and the draft reply are done in the background. Escalated tickets get no draft unless
   an agent asks for one.

| Priority | Reply within | If escalated |
|---|---|---|
| Critical | 1 hour | 1 hour |
| High | 4 hours | 2 hours |
| Medium | 24 hours | 12 hours |
| Low | 72 hours | 36 hours |

| Category | Team |
|---|---|
| Billing | Billing Team |
| Technical | Technical Support |
| Account | Account Management |
| Feature Request | Product Team |
| Complaint | Customer Success |

Critical tickets go to the team's `(Escalation)` queue. Escalated ones go to
`Senior Escalation - <team>`.

If Groq is down or over its limit, the ticket is still saved. It goes in as a high-priority
complaint with a summary that starts "Needs sorting", and an agent sets the right values.

When an agent corrects a category, similar tickets that arrive later are triaged with the
corrected one as precedent.

## Architecture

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

The graph is in `app/graph.py`. The API calls it through `run_triage()` in
`app/observability/runner.py`, which logs latency and token use for each ticket as JSON.

Embeddings are stored in the same database as the tickets. They come from
all-MiniLM-L6-v2, which runs locally on ONNX Runtime. Postgres searches them with pgvector.
On SQLite, `app/db/session.py` registers an equivalent distance function, so both run the
same query.

[docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md) explains the design decisions and what would
have to change for much higher volume.

## Running it

You need a [Groq API key](https://console.groq.com/keys). The free plan is enough to try it:
each ticket takes up to three model calls, and the plan allows 10 a minute.

```bash
git clone https://github.com/Avan1sh/customer-support-triage-router.git
cd customer-support-triage-router
cp .env.example .env
```

Set `GROQ_API_KEY` in `.env`, then use either Docker or a local Python.

### With Docker

```bash
docker compose up --build -d
docker compose exec api python -m scripts.create_agent you@example.com "Your Name"
```

The second command asks for a password and creates your sign-in. The workspace is at
http://localhost:8001/workspace and the API docs are at http://localhost:8001/docs.

Tickets are kept in a Docker volume. `docker compose down -v` deletes them.

### Without Docker

This needs Python 3.13, and Node.js 22 for the frontend.

```bash
python -m venv .venv
source .venv/bin/activate          # PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m scripts.create_agent you@example.com "Your Name"
python -m uvicorn app.api.main:app --port 8001
```

The first ticket is slow because it downloads the embedding model (80 MB).

Start the frontend in a second terminal:

```bash
cd store
npm install
npm run dev
```

http://localhost:5173 is a small demo shop with a contact form. The agent pages are at
`/workspace` and `/dashboard`. The dev server forwards `/api` to port 8001; set
`VITE_API_TARGET` if the API runs somewhere else.

To see the triage without a server or a database, run `python run_pipeline.py`. It sorts
four sample tickets:

```
[High    ] Billing         -> Billing Team                 (SLA 4h)
[High    ] Technical       -> Technical Support            (SLA 4h)
[Low     ] Account         -> Account Management           (SLA 72h)
[Critical] Technical       -> Technical Support (Escalation) (SLA 1h)
```

## API

```bash
curl -X POST http://localhost:8001/tickets \
  -H "Content-Type: application/json" \
  -d '{"text": "I was charged twice for order 1042 and want one payment refunded.", "email": "customer@example.com"}'
```

```json
{
  "ticket_id": 1,
  "category": "Billing",
  "priority": "High",
  "summary": "Customer was charged twice for order 1042 and requests a refund for one of the payments.",
  "assigned_team": "Billing Team",
  "sla_hours": 4,
  "escalated": false,
  "email_queued": false
}
```

`email_queued` is false here because no mail account was configured. You can also send
requests from the docs page at `/docs`.

| Method | Path | Access | Description |
|---|---|---|---|
| POST | `/tickets` | public | Triage and save a ticket |
| POST | `/chat` | public | Chatbot reply |
| GET | `/health` | public | Liveness check |
| POST | `/auth/login`, `/auth/logout` | public | Start or end an agent session |
| GET | `/auth/me`, `/auth/agents` | agent | The signed-in agent; everyone a ticket can be assigned to |
| GET | `/tickets` | agent | List, with `status`, `priority`, `team`, `search`, `limit` and `offset` |
| GET | `/tickets/teams` | agent | Teams a ticket can be moved to |
| GET | `/tickets/{id}` | agent | One ticket with its draft and history |
| PATCH | `/tickets/{id}` | agent | Change status, priority, category, team or assignee |
| POST | `/tickets/{id}/draft` | agent | Write a new draft |
| POST | `/tickets/{id}/reply` | agent | Email a reply to the customer |
| GET | `/analytics` | agent | Counts by priority, category, status and team |

Agent sessions use an httpOnly cookie and last 12 hours. A visitor can send 10 tickets and
30 chat messages per 10 minutes. After five wrong passwords for an account, the same visitor
has to wait 15 minutes.

### Chatbot

`POST /chat` answers questions from a help file and a product list, and collects the details
when a customer reports a problem. It keeps no state, so the client sends the conversation
each time (20 messages at most):

```json
{"messages": [{"role": "user", "content": "How long do I have to return something?"}]}
```

`asking_for` in the response names the detail the bot wants next. Once it has everything, or
the customer asks for a person, `ticket` holds the text of a ticket. Show that to the
customer, and if they agree, post it to `/tickets` with their email, the conversation as
`messages`, and a random UUID as `chat_id`. Posting the same `chat_id` again returns the
ticket that already exists.

The demo shop has no chat window, so you need your own client for this endpoint. The help
file in `data/knowledge/` and the order number format in `app/chat.py` were written for one
particular shop. For yours, change those along with `STORE_NAME`, `KNOWLEDGE_FILE` and
`STORE_PRODUCTS_URL`.

## Configuration

`.env.example` documents every setting. These are the ones you are most likely to need:

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Required |
| `GROQ_MODEL` | Model for triage and drafts, and for the other calls unless they have their own |
| `DATABASE_URL` | SQLite file by default; takes a Postgres URL (pgvector required) |
| `BREVO_API_KEY`, or `SMTP_USERNAME` and `SMTP_PASSWORD` | Outgoing email. Without either, messages are printed to the log and not sent |
| `EMAIL_FROM` | Sender address |
| `ALLOWED_ORIGINS` | Sites whose pages may call the API; all by default |
| `COOKIE_SECURE` | Set to `true` behind HTTPS |
| `CLIENT_IP_HEADER` | Header with the visitor's address, if you run behind a proxy |

[docs/DEPLOY.md](docs/DEPLOY.md) covers hosting on Render with a Neon database. The store
name, product URL and allowed origin in `render.yaml` belong to one shop, so replace them.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests replace the model with fixed answers and run on a temporary SQLite file. Set
`TEST_DATABASE_URL` to run them on Postgres, but point it at an empty database: they delete
everything in it.

### Triage accuracy

`python -m scripts.run_eval` scores the triage prompt against the 18 labelled tickets in
`data/eval/golden_set.jsonl`. With `openai/gpt-oss-120b` in December 2026:

| | Correct |
|---|---|
| Category | 18 of 18 |
| Priority | 10 of 18 |
| Priority, within one level | 17 of 18 |

Priority is the weak spot, and 18 tickets is a small sample. The script tests the prompt in
`app/triage.py`, which gets no past tickets. The API uses the one in `app/rag.py`, which
hasn't been scored.

The script sends five requests at a time, so on Groq's free plan it stops with a 429 error.
For the figures above, the same 18 tickets were sent one by one.

`python -m scripts.run_chat_eval` plays 30 scripted customers against the chatbot. That
takes about 70 requests, most of a day's allowance on the free plan.

## Known limitations

- Drafts are written from the ticket and similar past tickets only. The model can't see
  orders or payments but sometimes writes as if it had checked them, so read a draft
  before you send it.
- Customers' answers to emails go to the `EMAIL_FROM` inbox. They aren't added to the
  ticket.
- Ticket text goes to Groq as written. Card numbers are the only thing removed.
- Every agent can see and change every ticket. There are no roles.
- Rate limits and sign-in blocks are held in memory, so they reset on restart and aren't
  shared between processes.
- The similarity search reads every stored embedding. Past some tens of thousands of
  tickets it will need an index.
- There is no migration tool. `init_db()` adds missing tables and nullable columns at
  startup, and anything beyond that is manual.

## Layout

```
app/            the service: graph, prompts, routing rules, chatbot
  api/          FastAPI routes, rate limits, request and response models
  db/           tables, queries, engine setup
  eval/         scoring for the two evaluation scripts
store/          React app: demo shop, agent workspace, dashboard
scripts/        create an agent, run the evaluations
data/           chatbot help file, labelled tickets, scripted chats
experiments/    standalone scripts from early development, not used by the service
tests/          pytest suite
```

## License

[MIT](LICENSE)
