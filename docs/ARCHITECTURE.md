# Architecture and design

```text
 Browser (React)
   |  https: login, scores, predictions, chat, questions
   |  wss:   balls, chat and AI lines as they happen
   v
 API server (FastAPI, one process or several)
   |- routes          check the login, the role and the input
   |- scoring         one ball = one database transaction
   |- simulator       bowls the demo and simulated matches
   |- live hub        reads new rows and sends them to everyone watching
   |- commentator     asks Claude for a better line, in the background
   v
 Database (PostgreSQL, or SQLite on your computer)      Claude (optional)
```

**The database is the only source of truth.** Nothing that matters is held
only in memory, so a server can restart, or a second one can be added, without
losing a ball.

## Where things are

| Folder | What is in it |
|---|---|
| `backend/app/routes/` | One file per group of endpoints |
| `backend/app/services/` | The rules: scoring, players, predictions, chat, AI, cleanup |
| `backend/app/simulator.py` | The demo and simulated matches |
| `backend/app/websocket_manager.py` | The live hub |
| `backend/app/commentator.py` | The AI commentary worker |
| `backend/alembic/versions/` | Database changes, in order |
| `frontend/src/` | The website |
| `tests/`, `frontend/e2e/` | API tests, and tests in a real browser |

## Database

| Table | One row for each |
|---|---|
| `users` | Account, with a bcrypt password hash and a role |
| `matches` | Match, with its newest ball number and current cycle |
| `balls` | Delivery. `(match_id, seq)` is unique. |
| `predictions` | Prediction. One per fan, over, innings and cycle. |
| `chat_messages`, `chat_counters` | Message, and the newest number per match |
| `match_players` | Player in a line-up |
| `simulations` | Simulated match, and which server is scoring it |
| `commentary_jobs` | Ball waiting for an AI line |
| `chat_attempts`, `question_attempts` | Recent attempt, for the rate limits |

## How a returning fan gets every missed ball

1. Saving a ball locks its match, adds one to the match's counter, and stores
   the ball under that number, all in one transaction. So numbers within a
   match only go up and have no gaps, and a refused ball uses none.
2. The browser remembers the last number it showed. After a break it connects
   with `since=<that number>`.
3. The server **first joins the live feed, then reads the missed balls** from
   the database. A ball bowled in between arrives twice rather than never.
4. While sending, the server skips a number it has already sent, and if it sees
   a jump it reads the missing balls before going on.
5. The browser checks too: it ignores repeats, and reconnects if a number is
   missing.

The browser waits 1, 2, 4 and up to 15 seconds between tries, with a random
part, so that everyone does not return at the same instant.

The one exception is the demo: games older than the newest 20 finished ones
are deleted whole. A fan who returns after longer than that gets every ball
still stored, starting from the first ball of a game.

## How the AI is stopped from inventing statistics

**It is given facts, not asked to work them out.** For Ask the Match the server
computes the scores, batting and bowling figures from stored balls and sends
them as a numbered list. The AI must say which numbered facts it used.

**Its answer is then checked by ordinary code.** It is thrown away if it names
no facts, or contains a number, player or team that is not in the facts it
used. The fan gets a built-in answer computed from the database, or is told
that the data is not available. Commentary is checked in the same way, and
also for details that are never recorded, such as where the ball was hit.

This check compares numbers and names. It cannot prove that every sentence is
true: a wrong statement that uses only correct numbers and names could pass.

**It never delays a ball.** A ball is saved and sent with a plain line at once.
The AI line follows as a separate message. After three failures in a row the
server stops asking for 30 seconds, and the built-in answers take over.

## Other design decisions

- **Predictions and balls take the same lock**, so nobody can predict an over
  while its first ball is being saved. Points are given in the transaction of
  the ball that ends the over.
- **Admins cannot predict or chat as fans**, because they control the score.
- **One scorer per match.** A server takes a short lease on a match and extends
  it with every ball. If it crashes, the lease runs out and another continues.
- **Chat limits are stored in the database**, so reconnecting or reaching
  another server does not reset them.
- **Servers find each other's balls by checking the database** five times a
  second for each watched match. This needs no extra service. Redis Pub/Sub
  would replace it at a larger scale.

## Security

- Roles are checked by the server on every request. Signup always makes a fan.
- The server refuses to start with a missing, short or published signing key.
  With `ENVIRONMENT=production` it also insists on PostgreSQL and `https://`
  website addresses.
- **The login token is kept in the browser's `localStorage`**, so a harmful
  script running in the page could read it. To prevent such scripts, React
  escapes all text, the site inserts no raw HTML, and the built site has a
  Content Security Policy: only its own scripts run, and it can only connect
  to its own API. An `HttpOnly` cookie would be stronger, but needs protection
  against forged requests and a shared domain.

## Known limitations

- Login attempts are not limited, so use a long, unique admin password.
- A token works until it expires (24 hours). Logging out only removes it from
  the browser, and changing a password does not cancel old tokens.
- There is no email check and no password reset.
- The website cannot edit or delete matches, end an innings early, or show
  older demo games. The API can.
- Only the website warns before a simulation makes up placeholder players. A
  direct `POST /api/matches/{id}/simulate` makes them without asking.
- The word filter covers common English, Hindi and Tamil insults, not all.
- Fonts come from Google, so Google sees visitors' addresses.

## What breaks first at 100,000 fans

**This has not been tested, and today's setup would not survive it.** The
largest live test is 50 fans. What follows is reasoning, not measurement.

1. **The live server process.** With one ball every two seconds, 100,000 fans
   need 50,000 messages a second. One Python process sends them one at a time
   on one processor core, so balls would arrive late well before that. A
   single process would also run short of memory and open connections.
2. **The database, from ordinary requests.** Each open page asks for a summary
   every 30 seconds: over 3,000 requests a second, each adding up the balls.
   At the end of an over every page also reloads the leaderboard at once.
3. **Everyone returning together** after a restart. Each connection reads its
   own missed balls from the database.

What it would take, in the order that helps most:

| Step | Why |
|---|---|
| Send summaries and the leaderboard through the live feed, or cache them for a second or two | Removes nearly all repeated reads |
| Keep the newest few hundred balls in memory or Redis, and replay from there | Returning fans stop reaching the database |
| Redis Pub/Sub between servers, in place of checking the database | A ball is read once and handed to every server |
| Many separate live servers behind a load balancer, perhaps 20 to 50 with 2,000 to 5,000 fans each | Shares the sending. Measure one server first to find the true number. |
| A connection pooler and a larger PostgreSQL, with read copies | Many servers share few database connections |
| Run the simulator and AI worker as separate programs | Busy live servers cannot slow the scoring |

Because every message is numbered and stored, these steps change how messages
travel, not how fans catch up.
