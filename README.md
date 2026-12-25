# Cadence

Cadence turns articles into a week of posts for LinkedIn, Instagram and X. Claude drafts them. Code decides whether a post may go out: its numbers, its wording, who has to approve it, and when it's sent.

**[Open the live demo](https://sibrahimpa1.github.io/content-pipeline/)**

![The campaign board: audience by hour, results so far, and every post as its channel will show it](docs/screenshots/board.png)

The demo is a made-up campaign, stopped on a Tuesday. Switch between the writer, brand lead, legal and admin at the bottom left. "Demo time" skips forward, so you can watch posts go out and results come in.

## What it does

- **New article.** Paste an article or let your CMS send it. Cadence finds its numbers and quotes, picks the key points and drafts LinkedIn and X posts. A draft with a number, unit or quote that isn't in that article is never kept.
- **Rules learned from review.** When reviewers have the same wording taken out of two posts, the brand kit suggests banning it and shows which posts in flight would go back to the writer.
- **Board.** Every post from draft to sent, previewed the way its channel shows it, above a chart of each channel's audience and the next thing that needs you.
- **Calendar.** Drag posts onto the week, or place them with the keyboard. While a post moves, every hour shows its forecast or why it's blocked. Select several posts to shift them together. Every change can be undone.
- **Planner.** Places approved posts, holds slots for posts still in review and rearranges the week if you let it. You see each move with its reason, and apply all of them or only some.
- **Claims.** Every number and quote in a post is traced to its sentence in the article. Quotes must be word for word, on the channels the person agreed to. Embargoes block early slots.
- **Correct everywhere.** Type the right number and see what it does to every post before you press the button: the new wording, the slot it keeps, who has to approve it again, and the correction to post under anything already live. A post with another problem goes back to the writer.
- **Review.** Brand approves every post, and legal approves quotes and percentages. An edit cancels earlier approvals, and an approval given on an older version is refused. Each version can be compared and restored.
- **Pause.** Stops sending on the channels you pick. Resuming offers new slots for what was held, so nothing goes out in a burst.
- **Results.** Each post is compared with its forecast. The estimate for each audience peak comes with an 80% range and the number of posts behind it. A suggested move says how likely it is to be better.

| | |
|---|---|
| ![A campaign week with sent, scheduled and unplaced posts](docs/screenshots/calendar.png) | ![A review with the post, its checks and its approvals](docs/screenshots/review.png) |
| ![Planner preview with a reason for each move](docs/screenshots/plan.png) | ![Editor with problems marked in the text](docs/screenshots/editor.png) |
| ![An article with its numbers and quotes marked as claims](docs/screenshots/article.png) | ![A banned word suggested from past reviews, with the post it would send back](docs/screenshots/brand.png) |
| ![A correction and what it does to each post](docs/screenshots/claims.png) | ![Results against forecast and good hours per channel](docs/screenshots/results.png) |

## Run it

Python 3.9 or later. Tests also need Node.js. No API key is needed.

```bash
python -m cadence demo    # the campaign in the terminal
python -m cadence eval    # planted brand problems and guardrails
python -m cadence site    # rebuild site/index.html
pip install -r requirements.txt && python -m pytest -q
```

The service:

```bash
cp .env.example .env
python -m cadence token sam     # put the printed entry in CADENCE_TOKENS
docker compose up --build       # http://localhost:8007
```

Requests need `Authorization: Bearer <token>`. The routes are listed at the top of [`cadence/api.py`](cadence/api.py).

To draft with Claude (Python 3.10 or later), run `pip install anthropic` (the Docker image has it), then set `CADENCE_LIVE=1` and `ANTHROPIC_API_KEY`. The model is Claude Opus 5.6, which needs 30-day data retention. If it declines a request, a fallback model answers.

A CMS sends `POST /hooks/article` with `X-Cadence-Timestamp` and `X-Cadence-Signature: sha256=<HMAC of timestamp + "." + body>`, signed with `CADENCE_HOOK_SECRET`. Events go out the same way to `CADENCE_WEBHOOK_URL`: article added, post published, post held, claim changed.

## How it's built

| Part | Where |
|---|---|
| Brand rules, claim ledger, versions | `cadence/brand.py`, `claims.py`, `versions.py` |
| Articles to claims, key points and drafts | `cadence/story.py`, `drafting.py` |
| Planner and learning | `cadence/planner.py`, `model.py` |
| Posts, roles, calendar rules | `cadence/studio.py` |
| Service, API, worker | `cadence/service.py`, `api.py` |
| Jobs, audit log, tokens, storage | `cadence/platform/` |
| Demo page | `web/`, built by `cadence/sitebuild.py` from a week the service really ran (`midweek.py`) |

- **The model writes, code decides.** Claude's drafts go through the same checks as a person's. Problems go back to it once, and what still fails is dropped. If nothing usable is left, posts are made from the article's own sentences.
- **The planner is exact when it can be.** It searches by branch and bound, and says whether the plan is proven best or only the best found within its limit. Tests compare it with trying every arrangement of small weeks.
- **Nothing posts twice.** A publish job is leased and carries a request key. If a worker dies after a channel accepted a post, the next one looks the key up before sending again. The live connection has to offer that lookup.
- **Checks run again at send time.** A post is held if its approvals don't match its version, if it breaks a rule added since, or if it's more than two hours late.
- **One bad post doesn't rewrite the forecast.** Results update a prior, and a single post counts for at most three times better or worse than expected.
- **The browser runs the same rules.** The demo has no server, so the rules are ported to JavaScript. Tests run both versions on the same input and require the same output, including the rest of the demo week.
- **Repeats are safe.** An article is taken in once per address, a create with an `Idempotency-Key` makes one post, and each webhook event carries an id the receiver can use to drop repeats.
- **Safe by default.** Tokens are stored hashed, roles are checked on the server, callers are rate limited, the database refuses edits to the hash-chained audit log, and the service won't start without tokens unless you set `CADENCE_DEV=1`.

## Limits

- LinkedIn, Instagram, X and email are simulated. Claude, Slack and the outgoing webhook have live clients. They are tested against stand-ins, not the real services.
- The demo page doesn't call Claude. The first article's drafts are sample text from `cadence/recorded.json`, and drafts from other articles are made from their sentences.
- A new article gets no Instagram drafts, because those need an image. Its units and speakers are recognised in English.
- Corrections change digits. A number written as a word isn't found.
- It handles one campaign week for one team, on SQLite.
- The audit chain shows edits and gaps, but not entries cut from its end. Keep a copy elsewhere if that matters.

MIT, see [LICENSE](LICENSE). The page uses the Figtree font (OFL, [licence](web/fonts/figtree-LICENSE.txt)) and Lucide icons (ISC). All data is synthetic.
