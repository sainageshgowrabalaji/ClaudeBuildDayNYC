"""NYC Business Launchpad.

Type a business idea + NYC neighborhood -> Tavily pulls current rules from official
NYC/NYS sources and the local market -> Claude writes a cited, step-by-step launch plan.
"""

import asyncio
import json
import time
import os
from typing import AsyncIterator

import anthropic
import httpx
from dotenv import load_dotenv
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from tavily import TavilyClient

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
# Small, fast model for the map's structured extraction (from patelr31's map-view branch).
MAP_MODEL = os.getenv("MAP_MODEL", "claude-haiku-5-5")
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
GEO_HEADERS = {"User-Agent": "NYCBusinessLaunchpad/0.1 (hackathon)"}

# Official sources we want Tavily to prioritize for permits/licenses/rules.
OFFICIAL_DOMAINS = [
    "nyc.gov",
    "nyc-business.nyc.gov",
    "on.nyc.gov",
    "ny.gov",
    "tax.ny.gov",
    "dos.ny.gov",
    "sla.ny.gov",
    "agriculture.ny.gov",
    "irs.gov",
    "sba.gov",
]

tavily = TavilyClient(api_key=os.environ.get("TAVILY_API_KEY", ""))
claude = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY

app = FastAPI(title="NYC Business Launchpad")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---------------------------------------------------------------------------
# Rate limiting (protects the API keys on a public deployment)
# ---------------------------------------------------------------------------
# In-memory sliding windows. On a serverless host each instance keeps its own counters, so treat these as a
# brake, not a hard cap: also set spend limits in the Anthropic and Tavily dashboards.
LIMIT_HOUR = int(os.getenv("RATE_LIMIT_HOURLY", "20"))  # API calls per visitor per hour
LIMIT_DAY = int(os.getenv("RATE_LIMIT_DAILY", "60"))  # API calls per visitor per day
LIMIT_GLOBAL_DAY = int(os.getenv("RATE_LIMIT_GLOBAL_DAILY", "300"))  # API calls across all visitors per day
_hits: dict[str, deque] = defaultdict(deque)
_global_hits: deque = deque()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-vercel-forwarded-for") or request.headers.get("x-real-ip") or ""
    return (fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown"))


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.method != "POST" or not request.url.path.startswith("/api/"):
        return await call_next(request)
    now = time.time()
    while _global_hits and now - _global_hits[0] > 86400:
        _global_hits.popleft()
    q = _hits[_client_ip(request)]
    while q and now - q[0] > 86400:
        q.popleft()
    in_hour = sum(1 for t in q if now - t <= 3600)
    if len(_global_hits) >= LIMIT_GLOBAL_DAY:
        msg, wait = "The demo has hit its daily limit. Please try again tomorrow.", 3600
    elif len(q) >= LIMIT_DAY:
        msg, wait = "You've reached today's limit for this demo. Please come back tomorrow.", 3600
    elif in_hour >= LIMIT_HOUR:
        msg, wait = "Too many requests this hour. Please wait a bit and try again.", 600
    else:
        q.append(now)
        _global_hits.append(now)
        return await call_next(request)
    return JSONResponse({"error": msg}, status_code=429, headers={"Retry-After": str(wait)})




class PlanRequest(BaseModel):
    idea: str  # e.g. "open a bakery in Astoria, Queens"


def _event(kind: str, **data) -> str:
    return json.dumps({"type": kind, **data}) + "\n"


def _search(query: str, official: bool, max_results: int = 5, time_range: str | None = None) -> list[dict]:
    kwargs = dict(query=query, search_depth="advanced", max_results=max_results)
    if time_range:
        kwargs["time_range"] = time_range
    if official:
        kwargs["include_domains"] = OFFICIAL_DOMAINS
    try:
        return tavily.search(**kwargs).get("results", [])
    except Exception as e:  # keep the demo alive if one query fails
        print(f"[tavily search failed] {query}: {e}")
        return []


def _extract(urls: list[str]) -> dict[str, str]:
    if not urls:
        return {}
    try:
        res = tavily.extract(urls=urls)
        return {r["url"]: r.get("raw_content") or "" for r in res.get("results", [])}
    except Exception as e:
        print(f"[tavily extract failed]: {e}")
        return {}


SYSTEM_PROMPT = """You are NYC Business Launchpad, an expert guide to opening a small business in New York City.
You receive a founder's idea plus fresh research gathered moments ago from official NYC/NYS sources and the web.

Write a practical launch plan in Markdown with these sections:
## Snapshot
2-3 sentences: what this business needs in NYC and the biggest gotchas.
## Launch checklist
A numbered list (1., 2., 3. ...) in the order the founder should do things. Each item is ONE line in exactly this format:
**Short step title** · Agency: X · Fee: $Y or "verify" · Time: Z or "verify" [n]
Include business formation, EIN, NYS sales tax Certificate of Authority, the industry-specific permits/licenses/
inspections, signage/build-out (DOB) if relevant, and insurance. Keep it to 8-12 steps.
## Inspections & first-year compliance
Bullets of recurring obligations and inspections, with citations.
## Local market snapshot
What the research says about the neighborhood and nearby competitors (name a few if found), with citations.
## Free help
NYC SBS / NYC Business Solutions / other free resources, with citations.
## Estimated timeline & startup fees
A short table.

Rules: only cite facts that appear in the sources; if a fee or timeline is not in the sources, say "verify with agency"
instead of guessing. Be concise and skimmable. End with one line reminding the founder to confirm with the agency."""


async def plan_stream(idea: str) -> AsyncIterator[str]:
    yield _event("status", message="Searching official NYC sources with Tavily...")

    queries = [
        (f"NYC permits and licenses required to {idea}", True),
        (f"NYC Department of Health DCWP inspection requirements {idea}", True),
        (f"New York State sales tax certificate of authority register new business NYC", True),
        (f"NYC Small Business Services free help starting a business {idea}", True),
        (f"{idea} neighborhood competitors market 2026", False),
    ]
    async def timed_search(q, official, time_range=None):
        t0 = time.perf_counter()
        res = await asyncio.to_thread(_search, q, official, 5, time_range)
        return res, int((time.perf_counter() - t0) * 1000)

    async def timed_map():
        # Tavily Map: discover the official agency pages for this kind of business.
        t0 = time.perf_counter()
        base = _map_base(idea)
        try:
            data = await asyncio.to_thread(_tavily_post, "/map", {
                "url": base, "instructions": f"Pages about permits, licenses and requirements to {idea}",
                "max_depth": 2, "limit": 40, "allow_external": False, "timeout": 30,
            }, 45)
            urls = [u for u in data.get("results", []) if isinstance(u, str)]
        except Exception as e:
            print(f"[tavily map failed]: {e}")
            urls = []
        return base, urls, int((time.perf_counter() - t0) * 1000)

    # Change watch: only pages published in the last month, so recent rule changes surface.
    watch_q = f"NYC new rules or changes in the last month affecting small businesses that {idea}"
    timed, watch, mapped = await asyncio.gather(
        asyncio.gather(*[timed_search(q, official) for q, official in queries]),
        timed_search(watch_q, True, "month"),
        timed_map(),
    )
    results_lists = [r for r, _ in timed] + [watch[0]]
    for (q, official), (res, ms) in zip(queries, timed):
        yield _event("trace", tool="Tavily Search", detail=q,
                     filter="official domains" if official else "open web", count=len(res), ms=ms)
    yield _event("trace", tool="Tavily Search", detail="Change watch: " + watch_q,
                 filter="official domains · last 30 days", count=len(watch[0]), ms=watch[1])
    map_base, map_urls, map_ms = mapped
    yield _event("trace", tool="Tavily Map", detail="Official pages on " + map_base.split("/")[2],
                 filter="site map, depth 2", count=len(map_urls), ms=map_ms)

    # De-duplicate sources, keep order.
    sources: list[dict] = []
    seen = set()
    for results in results_lists:
        for r in results:
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            sources.append({"title": r.get("title", r["url"]), "url": r["url"], "content": r.get("content", "")})
    sources = sources[:18]
    # Add up to 2 pages that Tavily Map found and Search didn't.
    new_mapped = [u for u in map_urls if u not in seen and u.rstrip("/") != map_base.rstrip("/")][:2]
    for u in new_mapped:
        seen.add(u)
        sources.append({"title": u.split("/")[-1].replace(".page", "").replace("-", " ").strip() or u, "url": u, "content": ""})

    yield _event("status", message=f"Found {len(sources)} sources. Reading the top official pages with Tavily Extract...")

    official = [s["url"] for s in sources if any(d in s["url"] for d in OFFICIAL_DOMAINS)][:4]
    official += [u for u in new_mapped if u not in official]
    t0 = time.perf_counter()
    extracted = await asyncio.to_thread(_extract, official)
    yield _event("trace", tool="Tavily Extract", detail=f"{len(official)} official pages",
                 filter="full page text", count=sum(1 for v in extracted.values() if v),
                 ms=int((time.perf_counter() - t0) * 1000))
    for s in sources:
        if s["url"] in extracted and extracted[s["url"]]:
            s["content"] = extracted[s["url"]][:6000]

    yield _event(
        "sources",
        sources=[{"n": i + 1, "title": s["title"], "url": s["url"]} for i, s in enumerate(sources)],
    )
    yield _event("status", message="Writing your launch plan...")
    yield _event("trace", tool="AI model", detail="Writing your cited plan", filter="streaming", count=None, ms=None)

    research = "\n\n".join(
        f"[{i + 1}] {s['title']}\nURL: {s['url']}\n{s['content']}" for i, s in enumerate(sources)
    )
    user_msg = f"Founder's idea: {idea}\n\n<research>\n{research}\n</research>"

    async for ev in _claude_stream(SYSTEM_PROMPT, [{"role": "user", "content": user_msg}]):
        yield ev
    yield _event("done")


@app.post("/api/plan")
async def plan(req: PlanRequest):
    return StreamingResponse(plan_stream(req.idea.strip()[:300]), media_type="application/x-ndjson")


async def _claude_stream(system: str, messages: list[dict]) -> AsyncIterator[str]:
    """Stream Claude's answer token by token as NDJSON `text` events.

    The SDK stream is synchronous, so it runs in a worker thread and hands chunks back through a queue.
    """
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def run_claude():
        try:
            with claude.messages.stream(
                model=MODEL,
                max_tokens=16000,
                output_config={"effort": "low"},  # fast enough for a live demo
                system=system,
                messages=messages,
            ) as stream:
                for text in stream.text_stream:
                    loop.call_soon_threadsafe(queue.put_nowait, ("text", text))
                final = stream.get_final_message()
                if final.stop_reason == "refusal":
                    loop.call_soon_threadsafe(queue.put_nowait, ("error", "The AI declined this request."))
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", f"AI error: {e}"))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

    loop.run_in_executor(None, run_claude)
    while True:
        kind, payload = await queue.get()
        if kind == "done":
            break
        if kind == "text":
            yield _event("text", delta=payload)
        else:
            yield _event("error", message=payload)


CHAT_PROMPT = """You are Launchpad Copilot, a friendly, knowledgeable assistant for people starting or running a small business in
New York City. The founder may have a launch plan (below) built from numbered sources, and fresh web results for their
question are included too.

Answer ANY question the user asks, helpfully and directly: about their plan, NYC rules, costs, marketing, hiring,
funding, location, or anything else, including general questions. Never refuse just because a question is outside
the plan. Use the numbered sources when they are relevant and cite them like [3]; when they don't cover it, answer
from your own knowledge and say briefly what to double-check. Don't invent specific fees or legal deadlines; say
"verify with the agency" instead. Keep answers short and scannable: a direct answer first, then a few bullets."""


class ChatTurn(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    idea: str
    plan: str
    sources: list[dict]  # [{n, title, url}]
    history: list[ChatTurn] = []
    question: str


async def chat_stream(req: ChatRequest) -> AsyncIterator[str]:
    question = req.question.strip()[:500]
    yield _event("status", message="Checking fresh official sources with Tavily...")
    t0 = time.perf_counter()
    official, web = await asyncio.gather(
        asyncio.to_thread(_search, f"{question} {req.idea} New York City", True, 3),
        asyncio.to_thread(_search, f"{question} (context: {req.idea}, New York City)", False, 3),
    )
    ms = int((time.perf_counter() - t0) * 1000)
    yield _event("trace", tool="Tavily Search", detail=question, filter="official domains", count=len(official), ms=ms)
    yield _event("trace", tool="Tavily Search", detail=question, filter="open web", count=len(web), ms=ms)
    results = official + web
    yield _event("trace", tool="AI model", detail="Answering with citations", filter="streaming", count=None, ms=None)

    known = {s.get("url") for s in req.sources}
    new_sources = []
    for r in results:
        if r["url"] in known:
            continue
        known.add(r["url"])
        new_sources.append({"n": len(req.sources) + len(new_sources) + 1, "title": r.get("title", r["url"]),
                            "url": r["url"], "content": r.get("content", "")})
    if new_sources:
        yield _event("sources", sources=[{k: s[k] for k in ("n", "title", "url")} for s in new_sources])

    src_list = "\n".join(f"[{s['n']}] {s['title']} - {s['url']}" for s in req.sources)
    fresh = "\n\n".join(f"[{s['n']}] {s['title']}\nURL: {s['url']}\n{s['content']}" for s in new_sources) or "(none)"
    plan_text = req.plan[:20000] or "(no plan generated yet; answer generally for NYC)"
    context = (f"Founder's idea: {req.idea}\n\n<plan>\n{plan_text}\n</plan>\n\n"
               f"<plan_sources>\n{src_list}\n</plan_sources>\n\n<fresh_sources>\n{fresh}\n</fresh_sources>")
    messages = [{"role": "user", "content": context}, {"role": "assistant", "content": "Got it. What's your question?"}]
    for t in req.history[-8:]:
        if t.role in ("user", "assistant") and t.content.strip():
            messages.append({"role": t.role, "content": t.content[:4000]})
    messages.append({"role": "user", "content": question})

    yield _event("status", message="")
    async for ev in _claude_stream(CHAT_PROMPT, messages):
        yield ev
    yield _event("done")


@app.post("/api/chat")
async def chat(req: ChatRequest):
    return StreamingResponse(chat_stream(req), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# Local market map, space search, step walkthroughs, outreach (merged from patelr31/three-paths)
# ---------------------------------------------------------------------------

PARSE_PROMPT = """Extract from the founder's idea: the business type, the NYC neighborhood, and the borough.
Return ONLY JSON like {"business": "bakery", "neighborhood": "Astoria", "borough": "Queens"}.
Use an empty string for anything not stated."""

MAP_PROMPT = """You are a local market analyst helping an NYC small-business founder. You get web research and a
business idea. Extract REAL places that help the founder (a) know the local market: direct competitors in or near the
neighborhood, and (b) find customers: customer hubs such as farmers markets, street fairs, business improvement
districts, schools, hospitals, office clusters, transit hubs, community organizations and recurring events.

Return ONLY JSON, no prose:
{"summary": "2-3 sentences on the local market and best ways to reach customers, with [n] citations",
 "places": [{"name": "...", "kind": "competitor" or "customer_hub",
             "address": "street address or intersection in NYC exactly as in the sources, else empty string",
             "why": "one short sentence", "source_n": <number of the source>}]}

Rules: only include places named in the sources. Never invent an address. Skip places you cannot locate in NYC.
At most 6 competitors and 6 customer hubs."""


def _claude_json(system: str, user: str, max_tokens: int) -> dict:
    try:
        msg = claude.messages.create(
            model=MAP_MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(b.text for b in msg.content if b.type == "text")
        return json.loads(text[text.index("{") : text.rindex("}") + 1])
    except Exception as e:
        print(f"[claude json failed]: {e}")
        return {}


def _geocode(query: str, center: tuple[float, float] | None = None) -> tuple[float, float] | None:
    """Look up a place with OpenStreetMap Nominatim; with a center, restrict to ~5 km around it."""
    params = {"q": query, "format": "json", "limit": 1, "countrycodes": "us"}
    if center:
        lat, lon = center
        d = 0.06
        params.update(viewbox=f"{lon - d},{lat + d},{lon + d},{lat - d}", bounded=1)
    try:
        r = httpx.get(NOMINATIM_URL, params=params, headers=GEO_HEADERS, timeout=15)
        r.raise_for_status()
        hits = r.json()
        return (float(hits[0]["lat"]), float(hits[0]["lon"])) if hits else None
    except Exception as e:
        print(f"[geocode failed] {query}: {e}")
        return None


_geo_lock = asyncio.Lock()


async def _geocode_limited(query: str, center: tuple[float, float] | None = None):
    """Geocode while honoring Nominatim's 1 request/second limit across all concurrent requests."""
    async with _geo_lock:
        result = await asyncio.to_thread(_geocode, query, center)
        await asyncio.sleep(1.1)
    return result


async def map_stream(idea: str) -> AsyncIterator[str]:
    yield _event("status", message="Locating your neighborhood...")
    parsed = await asyncio.to_thread(_claude_json, PARSE_PROMPT, idea, 200)
    business = parsed.get("business") or idea
    hood = parsed.get("neighborhood") or "New York City"
    borough = parsed.get("borough") or ""
    place = f"{hood}, {borough}".strip(", ")

    center = await asyncio.to_thread(_geocode, f"{place}, New York")
    if not center:
        yield _event("error", message=f"Couldn't find '{place}' on the map.")
        yield _event("done")
        return
    yield _event("center", lat=center[0], lon=center[1], label=place)

    yield _event("status", message=f"Searching for {business} competitors and customers near {hood}...")
    queries = [
        f"{business} shops stores in {place} NYC address",
        f"{place} NYC farmers markets street fairs business improvement district events",
        f"{place} NYC schools hospitals offices foot traffic customers for a {business}",
    ]
    results_lists = await asyncio.gather(*[asyncio.to_thread(_search, q, False, 6) for q in queries])
    sources, seen = [], set()
    for results in results_lists:
        for r in results:
            if r["url"] not in seen:
                seen.add(r["url"])
                sources.append({"title": r.get("title", r["url"]), "url": r["url"], "content": r.get("content", "")})
    sources = sources[:15]

    yield _event("status", message=f"AI is picking real places out of {len(sources)} sources...")
    research = "\n\n".join(
        f"[{i + 1}] {s['title']}\nURL: {s['url']}\n{s['content'][:1500]}" for i, s in enumerate(sources)
    )
    data = await asyncio.to_thread(
        _claude_json, MAP_PROMPT, f"Business idea: {idea}\nNeighborhood: {place}\n\n<research>\n{research}\n</research>", 3000
    )
    yield _event(
        "summary",
        text=data.get("summary", ""),
        sources=[{"n": i + 1, "title": s["title"], "url": s["url"]} for i, s in enumerate(sources)],
    )

    placed = 0
    for p in (data.get("places") or [])[:12]:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        kind = "competitor" if p.get("kind") == "competitor" else "customer_hub"
        yield _event("status", message=f"Placing {p['name']} on the map...")
        coords = None
        if p.get("address"):
            coords = await _geocode_limited(f"{p['address']}, New York", center)
        if not coords:
            coords = await _geocode_limited(f"{p['name']}, {place}, New York", center)
        if not coords:
            continue
        n = p.get("source_n")
        url = sources[n - 1]["url"] if isinstance(n, int) and 1 <= n <= len(sources) else ""
        placed += 1
        yield _event(
            "place", name=p["name"], category=kind, address=p.get("address", ""),
            why=p.get("why", ""), url=url, lat=coords[0], lon=coords[1],
        )
    yield _event("done", placed=placed)


@app.post("/api/map")
async def map_view(req: PlanRequest):
    return StreamingResponse(map_stream(req.idea.strip()[:300]), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# Location panel: space for rent near a chosen place
# ---------------------------------------------------------------------------

SPACE_PROMPT = """You help an NYC founder who is considering a location. You get web research about commercial space
for rent or lease near a chosen spot. Extract real listings or listing pages and any rent benchmarks.

Return ONLY JSON, no prose:
{"summary": "2-3 sentences on what space is available and typical asking rents near here, with [n] citations. If the sources
 give no rent figures, say 'verify asking rents with a broker'.",
 "listings": [{"title": "...", "address": "street address or cross streets if in the source, else empty",
               "price": "asking rent exactly as written in the source, else empty",
               "size": "square footage exactly as written in the source, else empty",
               "note": "one short sentence on why it fits or what to check", "source_n": <number of the source>}]}

Rules: only include what the sources say. Never invent prices, sizes or addresses. A listing site's search page for the
area is acceptable as a listing if it names the area. At most 8 listings."""


class SpaceRequest(BaseModel):
    idea: str  # the founder's original idea, for business type
    name: str  # place the founder clicked
    address: str = ""
    neighborhood: str = ""  # e.g. "Astoria, Queens"
    lat: float | None = None  # map center, used to put listings on the map
    lon: float | None = None


async def space_stream(req: SpaceRequest) -> AsyncIterator[str]:
    anchor = req.address or f"{req.name}, {req.neighborhood}".strip(", ")
    area = req.neighborhood or "New York City"
    yield _event("status", message=f"Searching for commercial space near {req.name}...")
    queries = [
        f"commercial retail storefront space for rent near {anchor} NYC",
        f"{area} NYC storefront lease asking rent per square foot for a small business",
        f"vacant storefront available for lease {area} NYC {req.idea}",
    ]
    results_lists = await asyncio.gather(*[asyncio.to_thread(_search, q, False, 6) for q in queries])
    sources, seen = [], set()
    for results in results_lists:
        for r in results:
            if r["url"] not in seen:
                seen.add(r["url"])
                sources.append({"title": r.get("title", r["url"]), "url": r["url"], "content": r.get("content", "")})
    sources = sources[:14]

    yield _event("status", message=f"AI is reading {len(sources)} sources for listings...")
    research = "\n\n".join(
        f"[{i + 1}] {s['title']}\nURL: {s['url']}\n{s['content'][:1500]}" for i, s in enumerate(sources)
    )
    data = await asyncio.to_thread(
        _claude_json,
        SPACE_PROMPT,
        f"Founder's idea: {req.idea}\nChosen spot: {anchor}\n\n<research>\n{research}\n</research>",
        3000,
    )
    if not data.get("listings"):  # the extraction occasionally comes back empty; try once more
        data = await asyncio.to_thread(
            _claude_json,
            SPACE_PROMPT,
            f"Founder's idea: {req.idea}\nChosen spot: {anchor}\n\n<research>\n{research}\n</research>",
            3000,
        )
    yield _event(
        "space_summary",
        text=data.get("summary", ""),
        sources=[{"n": i + 1, "title": s["title"], "url": s["url"]} for i, s in enumerate(sources)],
    )
    count = 0
    for l in (data.get("listings") or [])[:8]:
        if not isinstance(l, dict) or not l.get("title"):
            continue
        n = l.get("source_n")
        url = sources[n - 1]["url"] if isinstance(n, int) and 1 <= n <= len(sources) else ""
        count += 1
        coords = None
        addr = str(l.get("address") or "")
        if req.lat is not None and req.lon is not None and addr and "no street number" not in addr.lower():
            coords = await _geocode_limited(f"{addr}, New York", (req.lat, req.lon))
        yield _event(
            "listing", title=l["title"], address=addr, price=l.get("price", ""),
            size=l.get("size", ""), note=l.get("note", ""), url=url,
            lat=coords[0] if coords else None, lon=coords[1] if coords else None,
        )
    yield _event("done", listings=count)


@app.post("/api/space")
async def space(req: SpaceRequest):
    req.idea, req.name, req.address, req.neighborhood = (
        req.idea[:300], req.name[:200], req.address[:200], req.neighborhood[:100],
    )
    if req.lat is not None and not (40.4 < req.lat < 41.0 and -74.3 < (req.lon or 0) < -73.6):
        req.lat = req.lon = None  # outside NYC: don't geocode
    return StreamingResponse(space_stream(req), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# Actionable launch checklist + per-step walkthrough


STEP_HELP_PROMPT = """You are NYC Business Launchpad coaching a first-time founder through ONE step of opening a business.
You get the step, and text from the official page where they do it (may be empty).

Write short, concrete Markdown with these sections:
## Before you start
What to gather: documents, numbers, logins.
## Do it
Numbered steps on the website or at the office. Use the page text for exact names of forms, buttons and fees.
## Mistakes to avoid
Two or three, only if the sources support them.
## Ready to paste
A short draft the founder can paste or say: for example a business description for the form, or a script for a call
to the agency. Skip this section if it does not apply.
## After you finish
What they receive and what step comes next.

Rules: only state fees, times and form names that appear in the step or the page text; otherwise say "check the page".
Do not claim to submit anything for them."""


class StepHelpRequest(BaseModel):
    idea: str
    title: str
    agency: str = ""
    action: str = ""
    apply_url: str = ""
    prepare: list[str] = []


async def step_help_stream(req: StepHelpRequest) -> AsyncIterator[str]:
    page = ""
    # Only read official pages, so this endpoint can't be used to make Tavily fetch arbitrary URLs.
    if req.apply_url.startswith("https://") and any(d in req.apply_url for d in OFFICIAL_DOMAINS):
        yield _event("status", message="Reading the official page...")
        got = await asyncio.to_thread(_extract, [req.apply_url])
        page = (got.get(req.apply_url) or "")[:8000]
    yield _event("status", message="AI is writing your walkthrough...")
    user_msg = (
        f"Founder's idea: {req.idea}\nStep: {req.title}\nAgency: {req.agency}\nFirst action: {req.action}\n"
        f"Prepare: {', '.join(req.prepare)}\nOfficial page: {req.apply_url or 'none'}\n\n<page>\n{page}\n</page>"
    )
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def run_claude():
        try:
            with claude.messages.stream(
                model=MODEL, max_tokens=4000, output_config={"effort": "low"}, system=STEP_HELP_PROMPT,
                messages=[{"role": "user", "content": user_msg}],
            ) as stream:
                for text in stream.text_stream:
                    loop.call_soon_threadsafe(queue.put_nowait, ("text", text))
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", f"AI error: {e}"))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

    loop.run_in_executor(None, run_claude)
    while True:
        kind, payload = await queue.get()
        if kind == "done":
            break
        yield _event("text", delta=payload) if kind == "text" else _event("error", message=payload)
    yield _event("done")


@app.post("/api/step-help")
async def step_help(req: StepHelpRequest):
    req.idea, req.title, req.action = req.idea[:300], req.title[:200], req.action[:500]
    req.apply_url, req.prepare = req.apply_url[:500], [p[:200] for p in req.prepare[:6]]
    return StreamingResponse(step_help_stream(req), media_type="application/x-ndjson")




OUTREACH_PROMPT = """You are NYC Business Launchpad helping a first-time founder go after ONE commercial space.
You get the listing details and, if it could be read, text from the listing page.

Write short, concrete Markdown with these sections:
## Who to contact
Name, company, phone and email ONLY if they appear in the listing text. Otherwise say they are not on the page and list
practical ways to find the right person: the contact or inquire button on the listing site, the broker sign in the window,
the listing agent shown on the listing site, and looking up the building's owner in NYC property records (ACRIS, from the
NYC Department of Finance). Say which of these applies to this listing.
## Questions to ask before you visit
8 to 10 questions a small-business tenant should ask: lease length and renewal options, rent and yearly increases, who pays
property tax, common-area charges and utilities, security deposit, tenant improvement or free-rent allowance, permitted use
for this business type, certificate of occupancy, exclusivity, and personal guarantee.
## Message you can send
A short, polite email or text from the founder asking for availability, a viewing and the key terms. Use [your name] and
[your phone] as placeholders. Mention the business type and that the founder can share financials.
## Before you sign
Get the lease reviewed by a commercial real-estate attorney. NYC Small Business Services offers free Commercial Lease
Assistance through SBS Connect (sbsconnect.nyc.gov); say to confirm eligibility there.
## Next steps in order
Visit, confirm use and certificate of occupancy, submit a letter of intent, negotiate, review the lease, and only then
start permits that need the address.

Rules: do not invent contact details, prices or lease terms. Facts about this listing come only from the listing text;
the rest is general guidance and should read as general guidance. Do not claim to contact anyone for the founder."""


class OutreachRequest(BaseModel):
    idea: str
    title: str
    address: str = ""
    price: str = ""
    size: str = ""
    url: str = ""


async def outreach_stream(req: OutreachRequest) -> AsyncIterator[str]:
    page = ""
    if req.url.startswith("https://"):
        yield _event("status", message="Reading the listing...")
        got = await asyncio.to_thread(_extract, [req.url])
        page = (got.get(req.url) or "")[:8000]
    yield _event("status", message="AI is writing your outreach plan...")
    user_msg = (
        f"Founder's idea: {req.idea}\nListing: {req.title}\nAddress: {req.address}\nAsking: {req.price}\n"
        f"Size: {req.size}\nListing URL: {req.url or 'none'}\n\n<listing_page>\n{page}\n</listing_page>"
    )
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def run_claude():
        try:
            with claude.messages.stream(
                model=MODEL, max_tokens=3500, output_config={"effort": "low"}, system=OUTREACH_PROMPT,
                messages=[{"role": "user", "content": user_msg}],
            ) as stream:
                for text in stream.text_stream:
                    loop.call_soon_threadsafe(queue.put_nowait, ("text", text))
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", f"AI error: {e}"))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

    loop.run_in_executor(None, run_claude)
    while True:
        kind, payload = await queue.get()
        if kind == "done":
            break
        yield _event("text", delta=payload) if kind == "text" else _event("error", message=payload)
    yield _event("done")


@app.post("/api/outreach")
async def outreach(req: OutreachRequest):
    req.idea, req.title, req.address = req.idea[:300], req.title[:200], req.address[:200]
    req.price, req.size, req.url = req.price[:100], req.size[:100], req.url[:500]
    return StreamingResponse(outreach_stream(req), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# More Tavily: Research (background brief) and Map (find official pages for a step)
# ---------------------------------------------------------------------------
TAVILY_API = "https://api.tavily.com"


def _tavily_post(path: str, body: dict, timeout: float = 60) -> dict:
    r = httpx.post(f"{TAVILY_API}{path}", json=body, timeout=timeout,
                   headers={"Authorization": f"Bearer {os.environ.get('TAVILY_API_KEY', '')}"})
    r.raise_for_status()
    return r.json()


class ResearchRequest(BaseModel):
    idea: str


@app.post("/api/research")
async def research_start(req: ResearchRequest):
    """Start a Tavily Research task: a cited background brief on the neighborhood and market."""
    idea = req.idea.strip()[:300]
    task = (f"Background brief for a founder who wants to {idea} in New York City. Cover: the neighborhood "
            "(demographics, foot traffic, transit, character), local demand and competition for this business type, "
            "typical commercial rents, recent news or changes affecting this kind of business in NYC, and the "
            "biggest risks and opportunities. Be concrete and NYC-specific.")
    try:
        data = await asyncio.to_thread(_tavily_post, "/research",
                                       {"input": task, "model": "mini", "output_length": "short"}, 30)
        return {"request_id": data.get("request_id"), "status": data.get("status", "pending")}
    except Exception as e:
        return JSONResponse({"error": f"Research could not start: {e}"}, status_code=502)


@app.get("/api/research/{request_id}")
async def research_get(request_id: str):
    """Poll a Tavily Research task (pending / in_progress / completed / failed)."""
    if not request_id.replace("-", "").isalnum() or len(request_id) > 100:
        return JSONResponse({"error": "bad id"}, status_code=400)

    def get():
        r = httpx.get(f"{TAVILY_API}/research/{request_id}", timeout=30,
                      headers={"Authorization": f"Bearer {os.environ.get('TAVILY_API_KEY', '')}"})
        return r.json()

    try:
        data = await asyncio.to_thread(get)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    content = data.get("content")
    if isinstance(content, dict):
        content = json.dumps(content, indent=2)
    return {"status": data.get("status"), "content": content or "",
            "sources": [{"title": s.get("title") or s.get("url"), "url": s.get("url")} for s in data.get("sources") or []]}


class PagesRequest(BaseModel):
    step: str


# Tavily Map can't crawl nyc-business.nyc.gov (it returns no pages), so map the agency section that fits the step.
MAP_BASES = [
    (("food", "health", "dohmh", "vendor", "vending", "restaurant", "kitchen", "commissary", "inspection", "cart", "truck"),
     "https://www.nyc.gov/site/doh/business/food-operators.page"),
    (("sales tax", "certificate of authority", "tax"), "https://www.tax.ny.gov/bus/st/register.htm"),
    (("dcwp", "license", "consumer", "worker", "salon", "nail", "sidewalk", "stoop", "cafe"),
     "https://www.nyc.gov/site/dca/businesses/licenses.page"),
]
MAP_DEFAULT = "https://www.nyc.gov/site/sbs/businesses/businesses.page"


def _map_base(step: str) -> str:
    low = step.lower()
    for words, url in MAP_BASES:
        if any(w in low for w in words):
            return url
    return MAP_DEFAULT


@app.post("/api/official-pages")
async def official_pages(req: PagesRequest):
    """Tavily Map: list the official agency pages that match one checklist step."""
    step = req.step.strip()[:200]
    bases = [_map_base(step)]
    if bases[0] != MAP_DEFAULT:
        bases.append(MAP_DEFAULT)
    try:
        urls: list[str] = []
        for base in bases:
            data = await asyncio.to_thread(_tavily_post, "/map", {
                "url": base,
                "instructions": f"Pages that explain how to apply for or complete: {step}",
                "max_depth": 2, "limit": 40, "allow_external": False, "timeout": 40,
            }, 60)
            urls += [u for u in data.get("results", []) if isinstance(u, str) and u not in urls]
            if urls:
                break
        return {"urls": urls[:8], "base": bases[0]}
    except Exception as e:
        return JSONResponse({"error": f"Map failed: {e}"}, status_code=502)


@app.get("/")
async def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))
