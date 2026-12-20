# ============================================================
#  R.S. - Red Shirt AI Agent
#  research.py — deep research agent (multi-hop, with citations)
#
#  OpenJarvis's deep_research agent: decompose the question, search,
#  read the sources, then synthesize an answer that points at what
#  it actually read. RS does the same in three stages:
#
#     plan  →  sub-questions (LLM, no tools)
#     read  →  search + fetch (plain HTTP — no browser, no API keys)
#     write →  synthesis with [n] citations and a source list
#
#  Search backends, in order (all verified to work from this machine,
#  where Google/DDG/Bing actively block scrapers):
#     1. Tavily        — if RS_SEARCH_API_KEY is set (best quality)
#     2. Marginalia    — keyless, indie index, excellent for tech
#     3. Wikipedia     — entity/background, fully fetchable
#     4. Google News   — current events (headline context)
#  Anything that cannot be read as HTML is still cited from its
#  snippet, and the model is told which is which.
# ============================================================

import re
import json
import time
import threading
import hashlib

import requests
from bs4 import BeautifulSoup

import config
import engines
import traces


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")

MAX_SOURCES   = 6      # pages actually read per research run
SNIPPET_CHARS = 1500   # text kept per source
FETCH_TIMEOUT = 12
FETCH_DEADLINE = 16   # max seconds waiting on all page fetches
SEARCH_DEADLINE = 18   # max seconds waiting on all search backends


# ============================================================
#  PART 1 — SEARCH BACKENDS
# ============================================================

def _search_tavily(query, limit=5):
    """Tavily — LLM-oriented search, used when the user adds a key."""
    key = getattr(config, "SEARCH_API_KEY", "")
    if not key:
        return []
    try:
        r = requests.post("https://api.tavily.com/search",
                          json={"api_key": key, "query": query,
                                "max_results": limit,
                                "include_answer": False},
                          timeout=15)
        data = r.json()
        return [{"title": x.get("title", ""), "url": x.get("url", ""),
                 "snippet": x.get("content", "")[:SNIPPET_CHARS],
                 "kind": "web", "fetchable": True}
                for x in data.get("results", [])[:limit]]
    except Exception:
        return []


# Marginalia answers one request at a time — three concurrent queries from
# the research stage get throttled into empty replies. This lock turns the
# stampede into a polite queue (each call is ~1s, so it costs almost nothing).
_marg_lock = threading.Lock()
_marg_last = 0.0


def _search_marginalia(query, limit=5, attempts=2, budget=9.0):
    """Takes the host lock, then runs the real query (see _marg_query)."""
    with _marg_lock:
        return _marg_query(query, limit, attempts, budget)


def _marg_query(query, limit=5, attempts=2, budget=9.0):
    """
    Marginalia indie index. Two paths, most reliable first:
      1. their public JSON API (keyless, stable)
      2. the legacy HTML endpoint (scrape) — used if the API fails
    Both intermittently serve stubs, so both retry once — but the whole
    function is capped at `budget` seconds so one slow index can never
    stall the search stage.
    """
    deadline = time.time() + budget

    # ── 1. JSON API ──
    for attempt in range(attempts):
        if time.time() > deadline:
            return []
        # Per-attempt cap, NOT the whole budget: one slow attempt must
        # leave room for the fallback path below.
        wait_left = deadline - time.time()
        try:
            r = requests.get(
                "https://api.marginalia.nu/public/search/" +
                requests.utils.quote(query),
                headers={"User-Agent": UA},
                timeout=max(2, min(4.5, wait_left)))
            if r.status_code == 200:
                data = r.json()
                items = data.get("results", data if isinstance(data, list) else [])
                out = []
                for it in items[:limit]:
                    if not isinstance(it, dict):
                        continue
                    url   = it.get("url") or it.get("link") or ""
                    title = (it.get("title") or "").strip()
                    desc  = (it.get("description") or it.get("content")
                             or it.get("snippet") or "").strip()
                    if not url or not title:
                        continue
                    out.append({"title": title[:160], "url": url,
                                "snippet": (desc[:300] or f"{title} — "
                                            f"{url.split('/')[2]}"),
                                "kind": "web",
                                "fetchable": "news.google.com" not in url})
                if out:
                    return out
        except Exception:
            pass
        if attempt < attempts - 1:
            time.sleep(0.5)          # no sleep after the final attempt

    # ── 2. legacy HTML scrape ──
    for attempt in range(attempts):
        if time.time() > deadline:
            return []
        try:
            r = requests.get("https://old-search.marginalia.nu/search",
                             params={"query": query},
                             headers={"User-Agent": UA},
                             timeout=max(2, min(4.5, deadline - time.time())))
        except Exception:
            continue

        soup = BeautifulSoup(r.text, "html.parser")
        out = []
        for a in soup.select("div.url a[href]")[:limit * 3]:
            url = a.get("href", "")
            if not url.startswith("http"):
                continue
            title = a.get_text(" ", strip=True)
            if not title or len(title) < 4:
                continue
            out.append({"title": title[:160], "url": url,
                        "snippet": f"{title} — {url.split('/')[2]}",
                        "kind": "web",
                        "fetchable": "news.google.com" not in url})
            if len(out) >= limit:
                break

        if out:
            return out
        if attempt < attempts - 1:
            time.sleep(0.5)
    return []


# Words too generic to prove a result is about the query.
_STOP = {"what", "who", "how", "why", "when", "where", "that", "this",
         "from", "about", "into", "does", "with", "your", "have",
         "been", "tell", "give", "explain", "some", "more", "most",
         "really", "would", "could", "should",
         # generic tech nouns — a Wikipedia article containing "features"
         # is not evidence about the query
         "features", "feature", "system", "systems", "framework",
         "agents", "agent", "tools", "tool", "memory", "learning",
         "code", "data", "video", "free", "open", "source", "best",
         "list", "using", "based", "work", "works", "run", "runs"}


def _relevant(hit, query):
    """
    Cheap relevance filter. Wikipedia's search is loose enough to
    return Marvel characters for an unrelated query — refuse those.
    Web/news results may prove relevance through their snippet;
    Wikipedia results must carry it in the TITLE, because a snippet
    can mention the query word in passing.
    """
    return _score(hit, query) > 0


def _score(hit, query):
    """
    How strongly is this result about the question? Used both to filter
    junk and to ORDER candidates — a page whose title carries the key
    term (the Stanford OpenJarvis pages) must outrank a listicle that
    only mentions it in passing.
    """
    words = [w for w in re.findall(r"[a-z0-9]{4,}", query.lower())
             if w not in _STOP]
    if not words:
        return 1

    title = hit.get("title", "").lower()
    blob  = title + " " + hit.get("snippet", "").lower() + " " + \
            hit.get("url", "").lower()

    title_hits = sum(1 for w in words if w in title)
    body_hits  = sum(1 for w in words if w in blob)

    if hit.get("kind") == "wiki":
        # Wikipedia only counts if the TITLE matches — a passing
        # mention in the body is not evidence about the query.
        return title_hits * 3 if title_hits else 0

    if title_hits:
        return title_hits * 3 + body_hits
    return body_hits if body_hits else 0


def _search_wikipedia(query, limit=3):
    """Wikipedia — authoritative, fully fetchable, great for entities."""
    try:
        r = requests.get("https://en.wikipedia.org/w/api.php",
                         params={"action": "query", "list": "search",
                                 "srsearch": query, "format": "json",
                                 "srlimit": limit},
                         headers={"User-Agent": UA}, timeout=10)
        hits = r.json().get("query", {}).get("search", [])
    except Exception:
        return []

    out = []
    for h in hits[:limit]:
        title = h.get("title", "")
        if not title:
            continue
        out.append({"title": f"Wikipedia: {title}",
                    "url": "https://en.wikipedia.org/wiki/"
                           + title.replace(" ", "_"),
                    "snippet": BeautifulSoup(h.get("snippet", ""),
                                              "html.parser").get_text(" ", strip=True),
                    "kind": "wiki", "fetchable": True})
    return out


def _search_news(query, limit=4):
    """Google News RSS — current events. Headline context only."""
    import xml.etree.ElementTree as ET
    try:
        r = requests.get(
            "https://news.google.com/rss/search",
            params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"},
            headers={"User-Agent": UA}, timeout=10)
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception:
        return []

    out = []
    for item in root.findall(".//item")[:limit]:
        title = (item.findtext("title") or "").strip()
        src   = item.find("source")
        pub   = (src.text or "") if src is not None else ""
        if title:
            out.append({"title": title[:180], "url": (item.findtext("link") or ""),
                        "snippet": f"[{pub}] {title}" if pub else title,
                        "kind": "news", "fetchable": False})
    return out


def _search(query, limit=5):
    """
    Merges every backend, best-first, de-duplicated by URL and
    filtered for relevance. The four backends run CONCURRENTLY —
    a slow/retrying index must not hold the whole answer hostage.
    Returns [{"title","url","snippet","kind","fetchable"}].
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from concurrent.futures import TimeoutError as FuturesTimeout

    providers = (_search_tavily, _search_marginalia,
                 _search_wikipedia, _search_news)
    merged = []

    # Don't use `with` here: leaving the block JOINS every thread, so one
    # slow/retrying index would stall the whole answer. Collect whatever
    # finishes inside the deadline, then walk away from the stragglers.
    pool = ThreadPoolExecutor(max_workers=len(providers))
    futures = {pool.submit(p, query, limit): p for p in providers}
    started = time.time()
    try:
        for future in as_completed(futures, timeout=SEARCH_DEADLINE):
            try:
                merged += [h for h in future.result()
                           if _relevant(h, query)]
            except Exception:
                continue
            # Enough evidence in hand — but never walk away before a real
            # web page shows up, or the answer degenerates to headlines.
            has_web = any(h.get("kind") == "web" for h in merged)
            if len(merged) >= limit + 4 and has_web:
                break
            if time.time() - started > SEARCH_DEADLINE * 0.85:
                break
    except FuturesTimeout:
        pass
    pool.shutdown(wait=False)

    seen, out = set(), []
    for r in merged:
        u = r["url"].split("#")[0]
        if u and u not in seen:
            seen.add(u)
            out.append(r)

    # readable pages first, and the indie web index beats Wikipedia
    priority = {"web": 0, "wiki": 1, "news": 2}
    out.sort(key=lambda r: (not r.get("fetchable", True),
                            priority.get(r["kind"], 3)))
    return out[:limit]


# ============================================================
#  PART 2 — FETCH (the reading part)
# ============================================================

def _fetch(url, max_chars=SNIPPET_CHARS):
    """
    Downloads a page and returns (title, readable_text, fetchable).
    Non-HTML payloads (PDF, images, redirects) come back unreadable
    so the caller can fall back to the search snippet instead.
    """
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=FETCH_TIMEOUT)
        r.raise_for_status()
    except Exception as e:
        return "", f"[could not fetch: {type(e).__name__}]", False

    ctype = r.headers.get("Content-Type", "").lower()

    # PDFs and binaries: we cannot read them without extra deps
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        return "", "", False
    if "html" not in ctype and "xml" not in ctype and "text" not in ctype:
        return "", "", False

    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe",
                     "nav", "footer", "header", "form"]):
        tag.decompose()

    title = (soup.title.get_text(strip=True) if soup.title else url)
    text  = re.sub(r"\s{2,}", " ", soup.get_text(" ", strip=True))

    if len(text) < 200:      # JS shell / consent wall / redirect page
        return title, "", False

    return title, text[:max_chars], True


# ============================================================
#  PART 3 — THE RESEARCH LOOP
# ============================================================

def text_of(sources):
    """Plain-text evidence dump — the fallback when no model can write."""
    return "\n\n".join(f"[{s['n']}] {s['title']}\nURL: {s['url']}\n"
                       f"{s['text'][:600]}" for s in sources)


def _evidence_block(sources):
    """
    Builds the SOURCES block under a total character budget. Six pages at
    SNIPPET_CHARS each is ~9k chars (~2.6k tokens) — over the prompt-token
    ceiling on a low credit balance, and mostly filler anyway. Trim the
    long tail, never the citation header.
    """
    budget = 7000
    per = max(400, budget // max(1, len(sources)))
    blocks = []
    for s in sources:
        blocks.append(f"[{s['n']}] {s['title']}\nURL: {s['url']}\n"
                      f"{s['text'][:per]}")
    return "\n\n".join(blocks)


def _plan(question, depth=2):
    """Asks the model to break the question into sub-questions."""
    prompt = (f"Break this research question into {max(1, depth) + 1} focused "
              f"sub-questions that a web search could answer:\n\n{question}\n\n"
              "Reply with ONLY a JSON array of strings, no prose.")

    try:
        reply = engines.chat_with_fallback(
            [{"role": "user", "content": prompt}], max_tokens=400)
        raw = reply.get("content") or ""
        if "```" in raw:
            raw = raw.split("```")[1].replace("json", "", 1)
        m = re.search(r"\[.*\]", raw, re.S)
        questions = json.loads(m.group(0)) if m else []
        questions = [str(q)[:200] for q in questions if isinstance(q, str)]
        return (questions[:depth + 1] or [question])
    except Exception:
        return [question]


def research(question, on_step=None, depth=2):
    """
    Runs a full research pass.
    Returns {"answer","sources":[{n,title,url,text,kind}],"text"}.
    """
    def emit(event):
        if on_step:
            try:
                on_step(event)
            except Exception:
                pass

    t0 = time.time()

    # ── Stage 1: plan — overlapped with the first search, because
    #    planning is a 7s LLM round-trip that needn't block reading ──
    emit({"type": "plan", "text": f"Planning research for: {question}"})
    from concurrent.futures import ThreadPoolExecutor as _Pool
    _pool = _Pool(max_workers=4)
    first_search = _pool.submit(_search, question, 5)
    sub_questions = _plan(question, depth)
    t_plan = time.time()

    # ── Stage 2: read (searches and pages run concurrently) ──
    sources, seen = [], set()
    headlines = []

    candidates = []
    queries = [q for q in sub_questions if q != question]

    # Original question first so the most direct evidence lands on top.
    for q in queries:
        emit({"type": "search", "query": q})
    emit({"type": "search", "query": question})

    futures = [first_search] + [_pool.submit(_search, q, 5) for q in queries]
    per_query = []
    for future in futures:
        try:
            per_query.append(future.result(timeout=SEARCH_DEADLINE + 8))
        except Exception:
            continue
    _pool.shutdown(wait=False)

    for hits in per_query:
        for hit in hits:
            url = hit["url"].split("#")[0]
            if url in seen:
                continue
            seen.add(url)
            rank = _score(hit, question)
            if rank > 0:
                hit["_rank"] = rank
                candidates.append(hit)

    # Strongest match with the actual question first — that is what puts
    # the Stanford pages above the "top 10 assistants" listicles.
    candidates.sort(key=lambda h: (h.get("_rank", 0),
                                   h.get("kind") == "web",
                                   h.get("fetchable", True)), reverse=True)
    candidates = candidates[:MAX_SOURCES]
    t_search = time.time()

    # Fetch every readable page at once — 6 serial fetches with a
    # 15s timeout is what made early versions take 90 seconds.
    to_fetch = [h for h in candidates if h.get("fetchable")]
    fetched = {}
    if to_fetch:
        from concurrent.futures import (ThreadPoolExecutor, as_completed,
                                        TimeoutError as _FTimeout)
        emit({"type": "fetch", "url": f"{len(to_fetch)} pages"})
        pool = ThreadPoolExecutor(max_workers=min(6, len(to_fetch)))
        pending = {pool.submit(_fetch, h["url"]): h for h in to_fetch}
        started = time.time()
        try:
            for future in as_completed(pending, timeout=FETCH_DEADLINE):
                hit = pending[future]
                try:
                    fetched[hit["url"]] = future.result()
                except Exception:
                    fetched[hit["url"]] = ("", "", False)
                # Everything readable is read — don't wait on stragglers.
                if len(fetched) >= len(pending):
                    break
                if time.time() - started > FETCH_DEADLINE * 0.75:
                    break
        except _FTimeout:
            pass
        pool.shutdown(wait=False)
        for hit in to_fetch:          # whatever never answered → snippet
            fetched.setdefault(hit["url"], ("", "", False))

    for hit in candidates:
        url = hit["url"].split("#")[0]
        text = hit.get("snippet", "")

        if hit.get("fetchable") and url in fetched:
            title, page_text, ok = fetched[url]
            if ok and page_text:
                text = page_text
            elif hit["kind"] == "news":
                headlines.append(hit["snippet"])
        elif hit["kind"] == "news":
            headlines.append(hit["snippet"])

        if not text.strip():
            continue

        sources.append({"n": len(sources) + 1,
                        "title": hit["title"] or url,
                        "url": url, "text": text,
                        "kind": hit["kind"]})
    t_fetch = time.time()

    # ── Stage 3: synthesize ──
    if not sources:
        answer = ("I could not reach any sources for that, sir — search is "
                  "being blocked from this network. I can still answer from "
                  "my own knowledge if you like.")
        emit({"type": "final", "text": answer})
        return {"answer": answer, "sources": [], "text": answer,
                "engine": "?", "latency_ms": int((time.time() - t0) * 1000)}

    evidence = _evidence_block(sources)

    headlines_block = ""
    if headlines:
        headlines_block = ("\n\nRECENT HEADLINES (context only, not read in full):\n"
                           + "\n".join(f"  - {h}" for h in headlines[:6]))

    prompt = (f"You are RS, a research agent. Answer the user's question using "
              f"the sources below. Cite with [n] after every claim.\n"
              f"Rules:\n"
              f"- Only cite sources you were given; never invent a [n].\n"
              f"- If the sources are thin or silent on part of the question, "
              f"say so plainly rather than guessing.\n"
              f"- Where you rely on your own general knowledge instead of a "
              f"source, mark it as (general knowledge).\n\n"
              f"QUESTION: {question}\n\nSOURCES:\n{evidence}{headlines_block}\n\n"
              f"Write a tight answer (max ~350 words) with inline [n] citations.")

    emit({"type": "final", "text": "Synthesizing with citations…"})

    try:
        reply = engines.chat_with_fallback([{"role": "user", "content": prompt}],
                                           max_tokens=700)
    except engines.EngineError as e:
        # No model to write with? Hand back the raw evidence — still useful.
        evidence_only = ("I read these sources but couldn't get a model to "
                         "summarize them, sir:\n\n") + text_of(sources)
        emit({"type": "final", "text": evidence_only})
        return {"answer": evidence_only, "sources": sources, "text": evidence_only,
                "engine": "none", "model": "none",
                "latency_ms": int((time.time() - t0) * 1000),
                "stages_ms": {"plan":   int((t_plan - t0) * 1000),
                              "search": int((t_search - t_plan) * 1000),
                              "fetch":  int((t_fetch - t_search) * 1000),
                              "write":  int((time.time() - t_fetch) * 1000)},
                "error": str(e)}
    answer = (reply.get("content") or "").strip()
    if not answer:
        answer = "The model returned nothing, sir. Try again?"

    refs = "\n\nSources:\n" + "\n".join(
        f"[{s['n']}] {s['title']} — {s['url']}" for s in sources)
    text = answer + refs

    result = {
        "answer":     answer,
        "sources":    sources,
        "text":       text,
        "engine":     reply.get("engine", "?"),
        "model":      reply.get("model", "?"),
        "latency_ms": int((time.time() - t0) * 1000),
        "stages_ms": {"plan":    int((t_plan - t0) * 1000),
                      "search":  int((t_search - t_plan) * 1000),
                      "fetch":   int((t_fetch - t_search) * 1000),
                      "write":   int((time.time() - t_fetch) * 1000)},
    }

    traces.record(preset="deep_research", engine=result["engine"],
                  model=result["model"], user_input=question,
                  steps=[{"type": "search", "name": "research",
                          "result": f"{len(sources)} sources "
                                    f"({sum(1 for s in sources if s['kind'] != 'news')} read)"}],
                  final=answer, usage=reply.get("usage", {}),
                  latency_ms=result["latency_ms"], ok=True,
                  extra={"sources": len(sources)})

    return result


def research_summary(question):
    """One-shot string version, for the agent tool."""
    return research(question)["text"]


def search_backends():
    """Status of each backend — used by rs doctor and the HUD."""
    return [
        {"name": "tavily",     "ready": bool(getattr(config, "SEARCH_API_KEY", "")),
         "note": "add RS_SEARCH_API_KEY to .env for best results"},
        {"name": "marginalia", "ready": bool(_search_marginalia("test", limit=1)),
         "note": "keyless indie web index"},
        {"name": "wikipedia",  "ready": bool(_search_wikipedia("test", limit=1)),
         "note": "keyless"},
        {"name": "google_news", "ready": bool(_search_news("test", limit=1)),
         "note": "keyless, headline context only"},
    ]


def _fetch_hash(url):
    return hashlib.md5(url.encode()).hexdigest()[:8]
