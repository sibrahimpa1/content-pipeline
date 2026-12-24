# Cadence: AI social media content automation, from one article to every channel, on brand

Cadence turns one article into posts for LinkedIn, Instagram and X. Claude drafts them, and code checks every post against the brand kit as you type: every number must come from the article, banned words, absolute claims and competitor names are blocked, and hashtags, emoji, product spelling and link tracking are fixed in one click. Code decides who must approve each post: brand always, and legal when a post quotes a customer or states a percentage. Approved posts go into a week calendar at the best times for each channel's audience, within the team's calendar rules. A publisher retries rate limits without posting twice, and it holds any post that no longer passes review when it's due.

**Live demo: https://sibrahimpa1.github.io/content-pipeline/**

The demo is a made-up campaign for Fieldnote (a field service scheduling tool) in the middle of its week. Switch between Nora (writer), Sam (brand lead) and Priya (legal) at the top right. You can:
- fix the drafts Claude got wrong;
- send them for review and approve them;
- drag posts onto the week, or press Auto-schedule;
- ask Claude for a post about the one key point nothing covers yet;
- add a banned word and watch it hit every post;
- run the publisher;
- open **Results** for the week as the service ran it: results against forecast, a post moved because of what they showed, and a rule change that pulled a post back days early;
- open **Admin** for jobs, retries, roles, integrations, the audit chain and logs.

![The campaign week: approved posts waiting, the calendar, and what's blocked](docs/screenshots/calendar.png)

## What it does

- **Brand checks while you type.** Problems are highlighted in the text itself. A blocking problem (a number that isn't in the article, a banned word, an absolute claim, a competitor, a missing image or alt text, a post that's too long) stops the post from going to review. Mechanical problems (product spelling, too many hashtags or emoji, too many exclamation marks, an untracked or missing link) have a Fix button, or Fix all.
- **Every number traced to the article.** The editor shows the sentence each number came from, and flags the ones that came from nowhere. The facts you can use are one click away.
- **Approvals decided by content.** Every post needs brand. A post with a customer quote or a percentage also needs legal. Writers can't approve, legal can't schedule, and an edit after approval resets it.
- **Previews per channel.** Posts show as they'll look: LinkedIn and Instagram cut at "see more", the Instagram image with its alt text, and X posts over 280 characters split at sentence boundaries into a numbered thread.
- **Coverage of the article.** Code checks which key points each post really carries, by the words in the post, not by what the model says. For a key point nothing covers, Claude drafts a post (the demo shows the day-five buddy check-in).
- **Scheduling that knows the rules.** Best times come from each channel's engagement history. The calendar rules are the posting window, a blackout day for the company offsite, at most two posts per channel a day, and four hours apart. Dragging a post lights up the slots it may use. Auto-schedule places headline posts first, each in its best free slot.
- **A publisher you can trust.** Every request carries an idempotency key (`P-01-v3`), so a retry after a rate limit never posts twice. At send time it re-checks approvals and the current brand rules, and holds a post if either changed after review.
- **A brand kit people can edit.** The brand lead adds or removes banned words and competitors, and every post is re-checked at once.

## The service

Behind the studio is a production-shaped service (`cadence/service.py`, `cadence/platform/`), run here through one campaign week with a fake clock:

- **Publishing is a job per post**, keyed by post, version and slot, and held until the slot. State, jobs and audit entries are saved in one transaction, and jobs are leased: if the worker dies right after a channel accepted a post, the next run asks the channel for the idempotency key before sending again. A post more than two hours late waits for a new slot, so an outage doesn't end in a burst. At send time it checks again that the approvals match the current version and that the post passes the current brand kit. A rate limit retries with the same idempotency key, so nothing posts twice; an expired channel token waits in the error queue until an admin reconnects the channel.
- **Results against forecast.** A day after a post goes out, its results are pulled and compared with the forecast its slot was chosen on. The best-time model learns from the gap, and posts still waiting are checked against what it learned. When a free slot now looks clearly better, the brand lead gets a proposal to move the post; nothing moves on its own.
- **Rule changes reach posts early.** When the brand lead bans a word, every post in review, approved or scheduled is rechecked at once. Posts that now break a rule go back to the writer with a note, and their publish jobs stand down, days before send time.
- **Plans.** Posts are placed by branch and bound over every free hour: forecast engagement, minus crowding on a channel and repeating a key point across channels, within hard rules (window, blackout, spacing, embargoes, expected reviews). Each move comes with its reason; applying is all or nothing and can be undone.
- **A claim ledger** built from the article: a corrected number blocks every post that still states it, with a one-click fix, and lists the published ones to repair. Quotes must be word for word, on the channels the person agreed to.
- **A pause** stops sending at once. Resuming gives the held posts new slots instead of a burst.
- **A weekly report** to Slack and email: what went out, what was held, results against forecast, and which key points of the article reached each channel.
- **Roles and a hash-chained audit log**, adapters with mocks for LinkedIn, Instagram, X, Slack, email and Claude, **structured JSON logs**, SQLite for jobs and state, and a FastAPI service.

![Results: engagement against forecast, a post moved, a rule change](docs/screenshots/results.png)

| Role | Can |
|---|---|
| Writer | Edit and submit posts, queue the week |
| Brand lead | Approve, schedule and queue, edit the brand kit, accept or decline moves, send the report |
| Legal | Approve posts with quotes or percentages |
| Admin | Reconnect channels, manage the error queue and settings, send the report |

## Run it

```bash
python -m cadence demo    # drafts → fixes → review → suggest → auto-schedule → publish, in the terminal
python -m cadence eval    # planted brand problems + every guardrail
python -m cadence site    # rebuild the live demo
pip install -r requirements.txt && python -m pytest -q
```

The service, with Docker:

```bash
cp .env.example .env
python -m cadence token sam          # put the printed entry in CADENCE_TOKENS
docker compose up --build            # http://localhost:8007
```

| Endpoint | What it does |
|---|---|
| `GET /api/posts` | Every post with its checks, approvals and slot (`Authorization: Bearer <token>`) |
| `POST /api/posts/{id}/submit\|approve`, `POST /api/posts/{id}/schedule` | The review flow and the calendar rules |
| `POST /api/plans`, `/api/plans/{id}/apply\|undo` | Preview a plan (place posts, shift several, resume after a pause), apply it whole or in part, undo it |
| `POST /api/pauses`, `/api/pauses/{id}/resume` | Stop sending on some channels at once; resume with new slots for what was held |
| `GET /api/claims`, `POST /api/claims/{id}/correct\|withdraw` | The claim ledger: posts that state the old number go back to the writer |
| `POST /api/week/queue` | A publish job per scheduled post, held to its slot; safe to press twice |
| `POST /api/brand/banned` | Ban a word; every post in flight is rechecked |
| `GET /api/results`, `/api/proposals`, `/api/reports`; `POST /api/proposals/{id}/accept\|decline` | Results, moves and the weekly report |
| `POST /api/channels/{name}/reconnect` | After a token expired; retries that channel's failed jobs |
| `GET /api/jobs`, `/api/errors`, `/api/audit`, `/api/logs`, `/api/health`; `POST /api/errors/{job}/retry\|drop`, `PUT /api/settings/{key}` | Admin |

Python 3.9+ with the standard library. The tests also need Node.js, to check that the editor's brand rules match Python's. No API key is needed: Claude's drafts are recorded in `cadence/recorded.json`. Swap `Studio`'s recorded drafts for live calls and its publisher for Buffer, LinkedIn, the Instagram Graph API or X (see `.env.example`), and the rest stays the same.

## How it works

| Part | File | What it decides |
|---|---|---|
| Brand rules | `cadence/brand.py` | Every check with its span in the text, the one-click fixes, the score, who must approve, coverage, thread splitting |
| Studio | `cadence/studio.py` | Post states, roles, edits that reset approvals, calendar rules, best slots and auto-schedule, the publisher with retries and send-time checks |
| Data | `cadence/data.py` | The made-up article, key points, brand kit, team and week |
| Service | `cadence/service.py`, `cadence/api.py` | Publish jobs held to their slots, send-time checks, results against forecast and the learned best times, move proposals, the brand recheck, the weekly report, roles and the audit log |
| Evals | `cadence/evals.py` | Each draft has brand problems planted in it, and the checks must find exactly those. Then every way around review and the calendar is tried. |
| Editor rules | `web/brand.js` | A port of `brand.py` for live checks. `tests/test_parity.py` runs both on the same posts and requires identical results |

## Design choices

- **Code decides, Claude drafts.** Claude is good at turning an article into a post for a channel. Whether the post may go out (its numbers, its words, who must sign it off, when it goes) is decided by code that can be tested.
- **Fix where you look.** Problems are marked in the text, the fix sits next to the problem, and the preview changes as you type. A writer never has to read a report and come back.
- **The calendar is the home screen.** Marketing teams think in weeks, so the main screen is the campaign week. Blocked drafts, the review queue and approved posts waiting for a slot sit in a tray beside it.
- **Hold rather than hope.** Rules and approvals are checked again at the last moment, because brand kits and posts change between review and send.

## Screenshots

| | |
|---|---|
| ![Editor with highlighted problems, number tracing and a LinkedIn preview](docs/screenshots/editor.png) | ![An X post split into a thread](docs/screenshots/thread.png) |
| ![Article coverage by key point](docs/screenshots/source.png) | ![Best times per channel](docs/screenshots/insights.png) |

## License

MIT, see [LICENSE](LICENSE). All data is synthetic.
