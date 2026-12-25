# What was missing, and what this round closes

Audit on 25 December 2026, before the work started: tests, evals, offline demo, a local run of the API and the live page.

| Gap | Status |
| --- | --- |
| Only the built-in article worked: source, link and campaign were constants | Closed: any article can be added, next to the ones already running |
| No drafting from a new article, live or offline | Closed: Claude drafts when a key is set, code checks every draft; without a key posts are made from the article's own sentences |
| `CADENCE_LIVE` in `.env.example` did nothing: the code read another name, and the service only ever used mocks | Closed for Claude, Slack and webhooks |
| No way in for a CMS and no way out for other tools | Closed: signed incoming and outgoing webhooks |
| Reviewers asked for the same change again and again and nothing was learned | Closed: words removed after change requests in two or more posts become a suggested rule |
| Banning a word gave no warning of what it would pull back | Closed: preview in the API, as on the page |
| No rate limit, no paging or filters, no protection from a repeated create | Closed |
| The schema had no numbered migrations, and the audit table could be edited with plain SQL | Closed: numbered migrations, and triggers that refuse updates and deletes |
| Live clients for LinkedIn, Instagram and X | Open: they need an approved app per platform. The service simulates them and says so |
| Images for Instagram drafts from a new article | Open: a new article gets LinkedIn and X drafts only |
| One workspace per install | Open |
