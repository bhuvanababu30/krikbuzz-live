# Deployment

**Status: prepared, not deployed.** `render.yaml` was written from Render's
documentation and has not been run there yet.

## Why Render

Everything can live in one place: a static website, a Python server that keeps
WebSockets open, and PostgreSQL next to it on a private network. HTTPS and
`wss://` are provided. One file, [`render.yaml`](../render.yaml), describes it.

| Part | Free plan | What it means here |
|---|---|---|
| Website | Free | No sleeping |
| API | Sleeps after 15 minutes without visitors | The demo stops, and the next visitor waits about a minute. It then goes on from the last ball. |
| PostgreSQL | **Deleted 30 days after it is made** | Upgrade it before then to keep accounts and points |

For an evaluation, where the demo must be running whenever someone looks, use
a paid plan for the API. Render says free plans are not for production. Check
[Render's prices](https://render.com/pricing) and
[free plan limits](https://render.com/docs/free) first.

SQLite is not an option: these servers lose their files on every restart. The
API refuses to start in production without PostgreSQL. A free database at
another company, such as Neon, is not advised: the demo reads enough data to
use up a small monthly transfer limit within days.

## Before you start

- The code must be on GitHub, because Render builds from there.
- Choose a **new admin email and password**. The password needs at least 12
  characters and must be used nowhere else. The first public version of this
  project contained an admin email and password. They have been removed from
  its history, but somebody may have copied them, so never use either again.
- Have an Anthropic API key ready if you want real AI. Set a spending limit on
  it. While someone is watching, the demo makes about 1,800 commentary
  requests an hour.

## Steps

1. Sign in at [dashboard.render.com](https://dashboard.render.com) and connect
   your GitHub account.
2. Choose **New → Blueprint** and pick this repository and its branch.
3. Render asks for `ADMIN_EMAIL`, `ADMIN_PASSWORD` and `ANTHROPIC_API_KEY`
   (which may be empty). Type them there, never in a file.
4. Choose **Apply**. Render makes the signing key and the database, applies the
   migrations, creates the admin and starts the server.
5. Open the `krikbuzz-live` site. If it cannot reach the API, look at
   `VITE_API_URL` on the website and `CORS_ORIGINS` on the API. They must be
   each other's `https://` addresses, with nothing after `.com`. Then redeploy
   both, because the website reads its setting while it is built.

## Check it

Replace `API` with your API's address, without `https://`.

1. `https://API/api/health` shows `{"status":"ok"}`.
2. Sign up as a fan. The demo should move without a refresh, with "Live updates
   on" shown.
3. Turn your network off for ten seconds and on again. The missed balls should
   appear, with none repeated.
4. Predict an over, send a chat message and ask a question.
5. Log in as the admin. Only then should the **Manage** tab be there.
6. Measure delivery from your computer:

   ```powershell
   backend\venv\Scripts\python tests/load/ws_load.py wss://API --clients 50
   ```

   Your computer's clock must be right, because the delay is measured with it.

## Later

- **New version:** deploy by hand from the dashboard, after the tests pass.
  Migrations run at the start. Back up first if there is a new one.
- **Backup:** `pg_dump` with the database's external address. The blueprint
  blocks outside access, so first allow your own address under the database's
  settings.
- **Change the admin password:** set the new `ADMIN_PASSWORD` in the API's
  settings, run `python create_admin.py --reset-password` from the service's
  shell (paid plans), and then remove the setting.
- **Log everyone out:** change `JWT_SECRET_KEY`.

## Another host

Any host works if it runs Python 3.13, allows WebSockets, ends HTTPS in front
of the server and offers PostgreSQL. Set `ENVIRONMENT=production` and the other
[settings](../README.md#settings), then run in `backend`:

```bash
python -m alembic upgrade head
python create_admin.py
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Also set `FORWARDED_ALLOW_IPS` to the address of the HTTPS proxy, so that the
server knows visitors use `https://`. Use `*` only if they cannot reach this
port any other way.
