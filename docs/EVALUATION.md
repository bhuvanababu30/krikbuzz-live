# Evaluation matrix

Checked on 26 December 2026, on one Windows 11 computer. Nothing here has been
measured on a public server yet.

- **Tested**: automated tests or a measurement show that it works.
- **Not yet verified**: built, but something it depends on has not been tried.
- **Not built**: not there.

## Summary

| Area | Points | Implemented | Tested | Not yet verified |
|---|---:|---|---|---|
| Authentication and roles | 10 | Yes | Yes | – |
| Live feed and data model | 12 | Yes | Yes | – |
| Realtime and reconnect | 20 | Yes | Yes, with 50 fans on one computer | Delay over the internet |
| Predictions and leaderboard | 15 | Yes | Yes | – |
| Fan chat | 10 | Yes | Yes, with a stand-in AI | Moderation by the real AI |
| AI commentary and Ask the Match | 18 | Yes | Yes, with a stand-in AI | Everything the real AI writes |
| Quality and engineering | 15 | Yes | Yes, in Chrome | Public address, real phones, screen readers |
| Optional bonuses | +30 | **Not built** | – | – |

## Test runs

| Check | SQLite | PostgreSQL 17.7 |
|---|---|---|
| API tests (`tests/`) | 476 of 476 passed | 473 of 473 passed* |
| Whole site in Chrome (`frontend/e2e/`) | 25 of 25 passed | 23 of 23 passed* |
| Website logic tests, lint, production build | 18 of 18 passed, no errors, built | – |

\* Run before the line-up form and its five tests were added.

**Production rehearsal.** The start command from `render.yaml`, in production
mode, on PostgreSQL and behind an HTTPS proxy, with 50 fans on `wss://` for 45
seconds:

| Measure | Result |
|---|---|
| Fans who got every ball in order, none missing or repeated | 50 of 50 |
| Fans who left and came back | 10, with 130 balls replayed |
| Delay from ball to fan | median 14 ms, slowest 28 ms |
| Deliveries over one second | 0 of 1,080 |
| At the same time | 115,200 old demo balls were deleted |

Server and fans were on the same computer, so the internet adds to these times.

## Requirement by requirement

### Authentication and roles

| Requirement | Status | Evidence |
|---|---|---|
| Signup, login, hashed passwords, JWT | Tested | `test_auth.py`, browser signup and login test |
| Expired and forged tokens refused | Tested | `test_auth.py`, browser expired login test |
| Roles checked by the server | Tested | `test_auth.py` tries every admin endpoint as a fan |
| Admin password not in the code | Tested | `test_setup.py`, and a scan of the full Git history |

### Live feed and data model

| Requirement | Status | Evidence |
|---|---|---|
| Every ball stored with a unique, rising number | Tested | `test_matches_and_balls.py`, also with balls sent in parallel |
| Totals, wickets, overs of legal balls, run rate | Tested | `test_scoring_regression.py`, `test_match_rules.py` |
| Wides, no-balls, byes, leg-byes, free hits, wickets | Tested | `test_scoring_regression.py`, `test_player_rules.py` |
| Batting and bowling scorecards | Tested | The browser test compares them with the server's |
| Demo always live, a ball at least every 3 seconds | Tested | `test_simulator.py`, `test_two_servers.py`. On a free hosting plan it pauses while the server sleeps. |

### Realtime and reconnect

| Requirement | Status | Evidence |
|---|---|---|
| Every ball within one second to 50 fans | Tested on one computer | Rehearsal above |
| Missed balls first, in order, then live ones | Tested | `test_live_feed.py` |
| No gaps or repeats after a server restart | Tested | Browser test that stops and starts the server |
| Another server takes over after a crash | Tested | `test_two_servers.py` |
| Returning after old demo games were deleted | Tested | `test_retention.py`, `feed.test.js` |

### Predictions and leaderboard

| Requirement | Status | Evidence |
|---|---|---|
| Lock with the first delivery of the over | Tested | `test_predictions.py`, also racing the first ball |
| One per fan per over | Tested | `test_predictions.py`, also sent in parallel |
| 10 points for the bucket, 3 for the next one | Tested | `test_predictions.py` |
| Leaderboard updates by itself when an over ends | Tested | Browser predictions test |

### Fan chat

| Requirement | Status | Evidence |
|---|---|---|
| Live and stored | Tested | `test_chat.py`, browser test with two fans |
| Five messages in ten seconds, enforced by the server | Tested | `test_chat.py`, also sent in parallel |
| Abuse refused with `422` | Tested for the word filter | `test_word_filter.py`, `test_chat.py` |
| AI moderation | **Not yet verified** with the real AI | Its handling is tested with a stand-in |
| Works when the AI fails | Tested | `test_chat.py`: errors, timeouts, repeated failures |

### AI commentary and Ask the Match

| Requirement | Status | Evidence |
|---|---|---|
| A line for every ball, stored and delivered | Tested | `test_commentary.py`. Without a key the line is a plain built-in one. |
| Never delays the score | Tested | `test_commentary.py`, with a slow AI |
| Falls back when the AI fails | Tested | `test_commentary.py`, `test_ask.py` |
| Answers come from stored data | Tested | `test_ask.py` compares the facts with the scorecards |
| Invented numbers and names thrown away | Tested | `test_ask.py`, `test_commentary.py` |
| Says so when the data has no answer | Tested | `test_ask.py` |
| Quality of the real AI's writing | **Not yet verified** | No API key was available. Run `check_ai.py`. |

### Quality and engineering

| Requirement | Status | Evidence |
|---|---|---|
| Phone, tablet and desktop layouts | Tested at 320, 768 and 1280 px | Browser layout test |
| Loading, empty and error states | Tested | Browser tests |
| Keyboard, labels, contrast | Tested | Browser accessibility tests |
| Real phones and screen readers | **Not yet verified** | – |
| PostgreSQL and migrations | Tested | Both test suites, and `test_setup.py` |
| Safe cleanup of old demo games | Tested | `test_retention.py` |
| Public address | **Not deployed** | Prepared in `render.yaml`, see [DEPLOYMENT.md](DEPLOYMENT.md) |
| 100,000 fans | **Not supported or tested** | Explained in [ARCHITECTURE.md](ARCHITECTURE.md) |

### Optional bonuses

| Feature | Status |
|---|---|
| Redis Pub/Sub between two servers | Not built. Two servers do work together through the database (`test_two_servers.py`). |
| AI innings summary with three highlights | Not built |
| Push notifications for wickets | Not built |
| Offline scorecard (PWA) | Not built |
| Asking by voice | Not built |

## The evaluator's three questions

[ARCHITECTURE.md](ARCHITECTURE.md) answers each one:

1. [How a returning fan gets every missed ball](ARCHITECTURE.md#how-a-returning-fan-gets-every-missed-ball)
2. [How the AI is stopped from inventing statistics](ARCHITECTURE.md#how-the-ai-is-stopped-from-inventing-statistics)
3. [What breaks first at 100,000 fans](ARCHITECTURE.md#what-breaks-first-at-100000-fans)

## Walkthrough, about eight minutes

1. Open the site as a fan. Watch two demo balls arrive without a refresh.
2. Open the browser's developer tools, go offline for ten seconds, and come
   back. The missed balls fill in.
3. Predict the next over. Try the over being bowled: it is locked.
4. Chat from two windows. Send six messages quickly to see the limit, then an
   insult to see it refused.
5. Ask "Who is the top scorer?", then "Who won the toss?", which is not stored.
6. Log in as the admin. Create a match, enter its line-ups, simulate it, stop it, and score a ball
   by hand.
7. Show that a fan has no **Manage** tab, and that the API answers `403`.
