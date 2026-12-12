# NYC Business Launchpad 🗽

**Track: Main Street** · Claude Build Day NYC

**Live demo:** https://nyc-business-launchpad.vercel.app · **Demo script:** [DEMO_SCRIPT.md](DEMO_SCRIPT.md)

## The problem
Opening a small business in NYC means navigating a dozen agencies (DOHMH, DCWP, DOB, FDNY, NYS Tax, SLA...), each with its own permits, fees, inspections and websites. First-time founders, many of them immigrants and non-native English speakers, lose weeks and thousands of dollars figuring out *what applies to them* and *in what order*.

## What it does
Type one sentence, like **"open a bakery in Astoria, Queens"**. In about a minute you get:
- a **step-by-step launch checklist** in the order to do it, with the responsible agency, fees and timelines,
- **inspections and first-year compliance** obligations,
- a **local market snapshot** of the neighborhood and nearby competitors,
- **free help** from NYC Small Business Services,
- every claim **linked to a live source**, so the founder can verify it,
- a **follow-up chat** ("Ask about your plan"): each question triggers a fresh Tavily search of official sources, and Claude answers grounded in the plan + sources, with citations.

## Beyond the plan: helping founders move forward
- **Interactive checklist.** The plan's launch checklist becomes checkboxes with a progress bar, saved in the browser. Optional sign-in keeps plans, checklist progress and chats under your name ("My plans").
- **Walk me through it** on any step: reads the official page with Tavily Extract and writes what to prepare, how to do it, mistakes to avoid, and text ready to paste. **Official pages** lists the relevant NYC Business pages for the step (Tavily Map).
- **Local market & customer map.** Competitors (red) and customer hubs (green) found by Tavily, placed on an OpenStreetMap map. Click a place, then **Find space to rent near here** for listings with rent, size and source.
- **Draft outreach** on a listing: who to contact (only what the listing shows, plus how to find the broker or owner), questions to ask, a message to send, and lease advice including NYC's free Commercial Lease Assistance.
- **Copilot.** Ask follow-up questions at any time; each one runs a fresh Tavily search and answers with citations.
- **Neighborhood research brief** (Tavily Research) and **Re-check for changes**.

## How it works
1. **Tavily Search** (`search_depth="advanced"`) runs 5 parallel queries: 4 restricted with `include_domains` to official sources (nyc.gov, NYC Business portal, ny.gov, tax.ny.gov, SLA, SBA, IRS) plus 1 open-web query for the local market and competitors.
2. **Tavily Extract** pulls the full text of the top official pages so the answer reflects current rules, not stale training data.
3. **Claude (claude-opus-5-5)** turns the numbered sources into a cited, ordered plan, streamed live to the page. It is told to cite only facts from the sources and to say "verify with agency" instead of guessing fees.

Chat: `POST /api/chat` sends the plan, its sources and the chat history; the server runs a new domain-restricted Tavily search for the question, appends any new sources (numbered after the plan's), and streams Claude's cited answer.

### API endpoints (`app.py`, all stream NDJSON unless noted)
| Endpoint | What it does |
|---|---|
| `POST /api/plan` | Cited launch plan (Tavily Search + Extract, Claude) |
| `POST /api/chat` | Copilot answer with fresh sources |
| `POST /api/map` | Competitors and customer hubs, geocoded with OpenStreetMap Nominatim |
| `POST /api/space` | Commercial space for rent near a place |
| `POST /api/outreach` | How to go after one listing |
| `POST /api/step-help` | Walkthrough for one checklist step |
| `POST /api/official-pages` | Official NYC Business pages for a step (Tavily Map) |
| `POST /api/research`, `GET /api/research/{id}` | Neighborhood research brief (Tavily Research) |

**Rate limiting.** `POST /api/*` is limited per visitor (default 20 an hour, 60 a day) and across all visitors (300 a day), set with `RATE_LIMIT_HOURLY`, `RATE_LIMIT_DAILY` and `RATE_LIMIT_GLOBAL_DAILY`. Counters are in memory per server instance, so also set spend limits in the Anthropic and Tavily dashboards.

Stack: Python FastAPI backend (`app.py`), single-page HTML frontend (`static/index.html`), NDJSON streaming.

## Run it
```bash
git clone <this repo> && cd nyc-business-launchpad
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then paste your ANTHROPIC_API_KEY and TAVILY_API_KEY
uvicorn app:app --reload
```
Open http://localhost:8000.

## Tavily skills used
- **Search** (advanced depth, official-domain filtering, open web) for the plan, copilot, map and rentals.
- **Extract** to read official agency pages, listings and step walkthroughs.
- **Map** to list the official NYC Business pages for any checklist step ("Official pages").
- **Research** for a cited background brief on the neighborhood, demand, rents and recent changes.
- Tavily has no monitor API, so "Re-check for changes" re-runs the map searches and shows what's new or gone.

## Exports
PDF (print stylesheet), Markdown (plan, checklist status, sources, research, copilot Q&A), checklist CSV, calendar reminders (.ics, one per open step, weekly), and copy to clipboard.

## Team
Built at Claude Build Day NYC by Sai ([@sainageshgowrabalaji](https://github.com/sainageshgowrabalaji)): app, UI and Copilot; Meg ([@built-by-meg](https://github.com/built-by-meg)): three-path idea and demo script; Rutul ([@patelr31](https://github.com/patelr31)): map, rentals, outreach, step walkthroughs, rate limiting and deployment.

## Disclaimer
Guidance, not legal advice. Always confirm requirements, fees and timelines with the agency.

## Deploy to Vercel
Vercel auto-detects the FastAPI `app` in `app.py`; `vercel.json` raises the function timeout to 300s so the streamed plan finishes.
1. Import the GitHub repo at vercel.com/new (Framework preset: FastAPI, no build settings needed).
2. Add env vars `ANTHROPIC_API_KEY` and `TAVILY_API_KEY`, then Deploy.
Or from the CLI: `npx vercel@latest`, then `npx vercel env add ANTHROPIC_API_KEY`, `npx vercel env add TAVILY_API_KEY`, `npx vercel --prod`.
