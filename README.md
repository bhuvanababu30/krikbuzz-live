# KrikBuzz Live

A live cricket match centre. Fans follow every ball as it is bowled, predict
overs, chat, and ask questions about the match. A demo match runs all the time.

- **Live scores** over WebSocket, with missed balls replayed after a break
- **Predictions** for each over, with a leaderboard
- **Fan chat** with a word filter, AI moderation and a rate limit
- **AI commentary** and **Ask the Match**, checked against the stored score
- **Admin tools**: create matches, enter line-ups, simulate them, or score them by hand

| Part | Built with |
|---|---|
| Website | React 19, Vite, axios, lucide-react |
| API and live feed | Python 3.13, FastAPI, SQLAlchemy, Alembic |
| Database | SQLite on your computer, PostgreSQL in production |
| AI | Anthropic Claude (optional, with built-in fallbacks) |

## Live Demo

| | Address |
|---|---|
| Website | [krikbuzz-live-zri4.onrender.com](https://krikbuzz-live-zri4.onrender.com/) |
| API | [krikbuzz-live-api-3u31.onrender.com](https://krikbuzz-live-api-3u31.onrender.com/) |
| API health check | [krikbuzz-live-api-3u31.onrender.com/api/health](https://krikbuzz-live-api-3u31.onrender.com/api/health) |

The health check answers `{"status":"ok"}` when the API is running.

**Exploring without admin access.** Sign up for a free fan account to follow
the demo match, predict overs, chat and ask questions. Administrative actions,
such as creating, simulating or scoring a match, need an admin account.

More documents: [architecture and design](docs/ARCHITECTURE.md) ·
[API](docs/API.md) · [deployment](docs/DEPLOYMENT.md) ·
[evaluation matrix](docs/EVALUATION.md)

## Run it on your computer

You need Python 3.13 and Node 22 or newer. Commands are for Windows
PowerShell; on macOS or Linux use `venv/bin/python` and `cp`.

### 1. Backend setup

From the project folder, create the Python environment and the settings file:

```powershell
cd backend
python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```

Generate a signing key:

```powershell
venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Open `backend/.env` and set `JWT_SECRET_KEY` to the printed value. Then create
the tables:

```powershell
venv\Scripts\python -m alembic upgrade head
```

Start the server, and leave this terminal open:

```powershell
venv\Scripts\python -m uvicorn app.main:app --reload
```

The API is now at http://127.0.0.1:8000, with a page to try it at `/docs` and a
health check at `/api/health`.

### 2. Frontend setup

In a second terminal, from the project folder:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and sign up. New accounts are fans.

### 3. Admin account creation

Only needed to manage matches. Set your own `ADMIN_EMAIL` and `ADMIN_PASSWORD`
(12 characters or more) in `backend/.env`. Then, in another terminal, from the
project folder:

```powershell
cd backend
venv\Scripts\python create_admin.py
```

Add `--reset-password` to change the password of an existing admin.

## Settings

The API reads these from the environment or `backend/.env`. That file is
ignored by Git and must never be committed.

| Name | Default | Meaning |
|---|---|---|
| `JWT_SECRET_KEY` | none, required | Signs logins. At least 32 characters. |
| `ENVIRONMENT` | `development` | `production` makes the server refuse unsafe settings. |
| `DATABASE_URL` | `backend/krikbuzz.db` | Database address. PostgreSQL in production. |
| `CORS_ORIGINS` | `http://localhost:5173` | Website addresses that may call the API, separated by commas. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | How long a login lasts. |
| `SIMULATOR_ENABLED` | `true` | Runs the demo and simulations. |
| `DEMO_INTERVAL_SECONDS` | `2` | Time between demo balls, 0.2 to 3. |
| `DEMO_OVERS` | `20` | Overs a side, used when the demo is first created. |
| `DEMO_KEEP_GAMES` | `20` | Finished demo games to keep. `0` keeps all. |
| `ANTHROPIC_API_KEY` | empty | Turns on the AI features. |
| `AI_MODEL` | `claude-haiku-5-5` | The model used for all three AI features. |
| `AI_MODERATION_TIMEOUT_SECONDS` | `4` | Then the word filter decides alone. |
| `AI_COMMENTARY_TIMEOUT_SECONDS` | `8` | Then the ball keeps its basic line. |
| `AI_ASK_TIMEOUT_SECONDS` | `10` | Then the built-in answer is used. |
| `AI_COMMENTARY_UNWATCHED_DEMO` | `false` | `true` pays for demo commentary nobody is watching. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | empty | Only used by `create_admin.py`. |

The website has one, read when it is **built**: `VITE_API_URL`, the address of
the API (default `http://127.0.0.1:8000`). With an `https://` address the live
feed uses `wss://`. Never put a secret in a `VITE_` setting: every visitor can
read it.

### AI features and fallbacks

The AI is optional. When `ANTHROPIC_API_KEY` is not set, every feature still
works using built-in behaviour:

| Feature | Without a key |
|---|---|
| Chat moderation | The word filter decides alone |
| Ball commentary | Each ball gets a plain line made from its stored details |
| Ask the Match | Built-in answers to common questions, from the stored score |

**Status:** the automated tests use a stand-in for the AI. The integration has
not yet been tested against the live Anthropic API, and this document does not
claim that it is enabled in the deployed version.

To turn it on, put your own key in `backend/.env` as `ANTHROPIC_API_KEY`,
restart the server, and check it from `backend`:

```powershell
venv\Scripts\python check_ai.py
```

This sends about five tiny requests about a made-up match, which your Anthropic
account pays for.

## Database and migrations

Alembic owns the tables. The server will not start if a migration is missing.

```powershell
venv\Scripts\python -m alembic upgrade head      # apply every migration
venv\Scripts\python -m alembic current           # show where you are
venv\Scripts\python -m alembic revision --autogenerate -m "What changed"
```

**Back up first.** For SQLite, stop the server and copy `backend/krikbuzz.db`.
For PostgreSQL use `pg_dump`. Moving existing SQLite rows to PostgreSQL is not
automated: a new PostgreSQL database starts empty.

## Demo match and simulator

- The match `demo` always runs, and starts again when it finishes. Each replay
  is a new *cycle*. Ball numbers keep increasing.
- An admin can simulate any other match from its **Manage** tab, or with
  `POST /api/matches/{id}/simulate`. Enter the line-ups there first: they
  cannot change after the first ball, and a match without them gets
  placeholder players.
- With several servers, only one scores each match. If it stops, another
  takes over within a few seconds.

**Cleaning up.** The demo bowls about 43,000 balls a day. Every 10 minutes the
server deletes the balls of demo games older than the newest 20 finished ones.
It never deletes users, predictions, points, chat or other matches, and it
keeps any demo game that a person may have scored. To look first, or do it by
hand:

```powershell
venv\Scripts\python clean_demo.py                    # only shows
venv\Scripts\python clean_demo.py --keep 5 --delete  # deletes
```

## Tests

Run these from the project folder. They use temporary databases, never yours,
and never call the real AI.

```powershell
backend\venv\Scripts\python -m pytest                # API, about 3 minutes
backend\venv\Scripts\python -m pytest frontend/e2e   # whole site in Chrome or Edge
cd frontend; npm test; npm run lint; npm run build
```

To run either pytest suite on PostgreSQL, point it at a server where it may
create databases. It makes new ones and drops them afterwards:

```powershell
$env:TEST_POSTGRES_URL = "postgresql://user:password@127.0.0.1:5432/postgres"
```

To measure live delivery on a running server:

```powershell
backend\venv\Scripts\python tests/load/ws_load.py ws://127.0.0.1:8000 --clients 50
```
