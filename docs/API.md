# API

Interactive documentation is served at `/docs` on a running server.

Send the token from signup or login as `Authorization: Bearer <token>`.
Errors look like `{"detail": "..."}`. Common ones: `401` not logged in, `403`
wrong role, `404` not found, `409` conflicts with the current state, `422`
invalid input, `429` too many requests (with a `Retry-After` header).

**Who** below: *anyone* needs no login, *user* is any logged-in account.

## Accounts

| Method and path | Who | Body or notes |
|---|---|---|
| `POST /api/auth/signup` | anyone | `{"name","email","password"}` → `{"token","user"}`. Always creates a fan. |
| `POST /api/auth/login` | anyone | `{"email","password"}` → `{"token","user"}` |
| `GET /api/auth/me` | user | The logged-in account |
| `GET /api/health` | anyone | `{"status":"ok"}` |

## Matches

| Method and path | Who | Body or notes |
|---|---|---|
| `GET /api/matches` | user | All matches, newest first |
| `POST /api/matches` | admin | `{"id","team1","team2","status","overs_limit"}` |
| `GET /api/matches/{id}` | user | One match |
| `PUT /api/matches/{id}` | admin | Change teams, status, innings or overs |
| `DELETE /api/matches/{id}` | admin | Needs `?force=true` if the match has any history |
| `GET /api/matches/{id}/summary` | user | Both innings, target and result |
| `POST /api/matches/{id}/complete-innings` | admin | End an innings early |
| `GET /api/matches/{id}/lineups` | user | Both teams |
| `PUT /api/matches/{id}/lineups` | admin | `{"team1":[{"name","is_bowler"}],"team2":[...]}`, before the first ball |

`demo` is played again and again. Each time is a *cycle*. Endpoints that take
`?cycle=` show the current one by default, and answer `404` for the score of a
game whose balls have been cleaned up.

## Balls and scorecards

| Method and path | Who | Body or notes |
|---|---|---|
| `GET /api/matches/{id}/balls?since=<seq>` | user | `{"balls":[...]}`: every stored ball after `seq`. Also `innings`, `cycle`. |
| `POST /api/matches/{id}/balls` | admin | Score one ball, see below |
| `GET /api/matches/{id}/score` | user | Live score. Takes `innings`, `cycle`. |
| `GET /api/matches/{id}/batting-stats?batter=` | user | One batter |
| `GET /api/matches/{id}/bowling-stats?bowler=` | user | One bowler |
| `GET /api/matches/{id}/commentary` | user | The line for each ball |

```json
{"innings": 1, "batter": "Asha Rao", "non_striker": "Bala Iyer",
 "bowler": "Kiran Das", "runs_batter": 4, "extras": 0, "extra_type": null,
 "is_wicket": false, "dismissal": null, "dismissed_player": null,
 "commentary": null}
```

`extra_type` is `wide`, `no_ball`, `bye` or `leg_bye`. The one-run penalty for
a wide or no-ball is added by the server, so `extras` holds only the runs on
top of it. Balls are refused with `400` if they break a cricket rule.

## Simulation

| Method and path | Who | Body or notes |
|---|---|---|
| `POST /api/matches/{id}/simulate` | admin | Optional `{"interval_seconds": 2, "balls": 30}` → `202` |
| `GET /api/matches/{id}/simulate` | admin | Its status |
| `DELETE /api/matches/{id}/simulate` | admin | Stop it. The demo cannot be stopped. |

## Predictions

| Method and path | Who | Body or notes |
|---|---|---|
| `POST /api/matches/{id}/predictions` | fan | `{"innings":1,"over":1,"bucket":"0-5"}`. Buckets: `0-5`, `6-10`, `11+`. |
| `GET /api/matches/{id}/predictions` | user | Your own only |
| `GET /api/matches/{id}/leaderboard` | user | Takes `cycle`, `limit` |

Overs count from 1. An over locks with its first delivery, even a wide: later
predictions get `409`, as does a second one for the same over. The right
bucket earns 10 points and the one next to it 3.

## Chat and questions

| Method and path | Who | Body or notes |
|---|---|---|
| `POST /api/matches/{id}/chat` | fan | `{"text"}`, up to 500 characters. `422` if abusive, `429` after 5 in 10 seconds. |
| `GET /api/matches/{id}/chat?limit=50` | user | Newest messages, oldest first |
| `POST /api/matches/{id}/ask` | user | `{"question"}`, optional `cycle` → `{"answer"}`. 20 a minute. |

## Live feed

`/ws?matchId=<id>&since=<seq>` — use `wss://` in production. Watching needs no
login, and anything a client sends is ignored.

- With `since`, every stored ball after that number is sent first, in order,
  and then live balls. Without it, the feed starts from now.
- `chatSince` and `commentarySince` do the same for the other two kinds of
  message, up to the newest 200.

| `type` | Its number | Contents |
|---|---|---|
| `ball` | `seq` | The ball, as in `/balls` |
| `chat` | `chat_seq` | `user_name`, `text`, `created_at` |
| `commentary` | `commentary_seq` | An AI line (`text`) for the earlier ball `ball_seq` |

Close codes: `4400` bad address, `4404` no such match, `4409` the match was
deleted or reset, so load it again.
