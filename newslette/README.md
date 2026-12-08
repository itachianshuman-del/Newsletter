# newsletter

A news briefing site built on your original `newsletter.py`. It reads from a catalog of 2,254 feeds, summarises stories with Gemini, shows trends, emails digests, and lets admins schedule digests at set times.

## What's inside

```
newsletter/
├── api/index.py              FastAPI app (all /api routes). Vercel runs this as one Python function.
├── core/feeds.py             Feed catalog: 246 publisher feeds + 2,008 Google News topic feeds
├── core/news.py              Fetching, Gemini curation, email HTML (your original logic, extended)
├── core/platform.py          Storage, login, roles, email sending, schedules, caching
├── public/index.html         The website (plain HTML/JS, no build step)
├── cli.py                    Command-line version, works like the old script
├── vercel.json               Vercel config (function, routes, daily cron)
├── .github/workflows/schedule.yml   Calls /api/cron every 15 minutes
├── requirements.txt
└── .env.example
```

## Roles

| | Member | Admin |
|---|---|---|
| Read briefings, filters, trends | Yes | Yes |
| Email a briefing | Up to 5 people, 20 emails a day | Up to 50 people |
| Create and run schedules | No | Yes |
| Add or remove users, change roles | No | Yes |
| Feed health checks | No | Yes |

The first admin is created automatically from `ADMIN_EMAIL` and `ADMIN_PASSWORD` the first time anyone opens the site. After that, the admin adds everyone else from the Users page.

## Run it on your laptop

```bash
cd newsletter
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate      # Mac / Linux
pip install -r requirements.txt
copy .env.example .env            # Windows  (cp on Mac/Linux), then fill in the values
uvicorn api.index:app --reload
```

Open http://127.0.0.1:8000 and sign in with your `ADMIN_EMAIL` and `ADMIN_PASSWORD`.
Locally, data is saved in `data/store.json`, so you don't need Redis.

To try the UI without any keys, open http://127.0.0.1:8000/?demo

## Gmail App Password

1. Turn on 2-Step Verification on the Gmail account.
2. Go to Google Account, Security, App passwords, and create one.
3. Put the 16-character password in `GMAIL_APP_PASSWORD` and the address in `GMAIL_ADDRESS`.

## Deploy to Vercel (via GitHub)

1. Push this folder to a new GitHub repository. `.env` is in `.gitignore`, so your keys stay out of GitHub.
2. In Vercel, click Add New, Project, and import the repository. No build settings are needed.
3. Add storage: in the Vercel project, open Storage, add **Upstash for Redis** from the Marketplace, and connect it to the project. Vercel adds `KV_REST_API_URL` and `KV_REST_API_TOKEN` automatically; the app reads those. Without Redis, users and schedules are lost on every deploy.
4. In Settings, Environment Variables, add everything from `.env.example` (`JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `CRON_SECRET`, `GEMINI_API_KEY`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`).
5. Redeploy, then open your `*.vercel.app` URL.

## Scheduling: how the timer works

Admins set a time, time zone and days for each schedule. Something has to "knock on the door" regularly so the app can check which schedules are due. That is `/api/cron`, protected by `CRON_SECRET`.

- **GitHub Actions (recommended).** `.github/workflows/schedule.yml` calls `/api/cron` every 15 minutes. In GitHub, go to Settings, Secrets and variables, Actions, and add `APP_URL` (your Vercel URL, no trailing slash) and `CRON_SECRET` (same value as in Vercel). GitHub can delay scheduled runs by several minutes when busy, which is why schedules have a 2-hour grace window and never send twice.
- **Vercel Cron (backup).** `vercel.json` also calls `/api/cron` once a day at 02:00 UTC (07:30 IST). On the free Hobby plan Vercel only allows daily cron jobs, so use GitHub Actions for exact times. On Pro you can change the schedule to `*/15 * * * *` and skip GitHub Actions. Check Vercel's current cron limits before relying on this.

You can test a schedule any time with **Send now** on the Schedules page.

## About the 2,254 feeds

- **246 publisher feeds** are listed by hand in `core/feeds.py` (BBC, The Hindu, TechCrunch, Rigzone, Snowflake's blog and many more).
- **2,008 Google News feeds** are generated: 20 categories x 10 search topics x 10 regions, plus 10 regional top-headline feeds. These are real Google News RSS search feeds, so they stay current.
- Only the slice you pick is fetched (about 20 to 40 feeds per request), so pages load quickly and stay inside Vercel's time limit. Results are cached for 10 minutes.
- Publishers sometimes move or close feeds. Use **Feed health** to see which ones fail, then remove or replace them in `core/feeds.py`.

To add your own category, add an entry to `CATEGORIES` in `core/feeds.py` with a list of `curated` feed URLs and 10 `queries`.

## Filters and trends

- Category, region and time window (6 hours to 7 days), AI summaries on or off
- Instant search within loaded stories; press Enter to search all feeds for that term
- Source filter, sort by relevance or newest, past-6-hours only, group by topic
- Insights: story volume over time, rising terms with sparklines, top sources, topics
- Trends page: volume chart, compare up to four terms over time, most-mentioned and fastest-rising terms, share by source and topic

## Command line

```bash
python cli.py --category Technology --region IN --hours 24 --stories 10
python cli.py --category "Oil, Gas & Drilling" --region US --email you@example.com
```
