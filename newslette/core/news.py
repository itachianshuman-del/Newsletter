"""Fetch feeds, curate with Gemini, compute trends, render email HTML."""
import json, os, re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import escape, unescape
from urllib.parse import urljoin

import requests

IST = timezone(timedelta(hours=5, minutes=30))
A = "{http://www.w3.org/2005/Atom}"
DCNS = "{http://purl.org/dc/elements/1.1/}"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.5",
}


# ----------------------------- FETCHING -----------------------------
def parse_dt(s):
    if not s:
        return None
    try:
        dt = parsedate_to_datetime(s)
    except Exception:
        try:
            dt = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except Exception:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _text(el):
    return "".join(el.itertext()).strip() if el is not None else ""


def fetch_one(url, max_per=15):
    """Return (stories, None) on success or ([], error_message) on failure."""
    try:
        r = requests.get(url, timeout=(5, 9), headers=HEADERS)
        r.raise_for_status()
        root = ET.fromstring(r.content)
    except Exception as e:
        return [], str(e)[:120]

    feed_title = _text(root.find("channel/title")) or _text(root.find(A + "title")) or url
    out = []
    for it in (root.findall(".//item") or root.findall(A + "entry"))[:max_per]:
        t_el = it.find("title")
        if t_el is None:
            t_el = it.find(A + "title")
        title = " ".join(_text(t_el).split())

        link = (it.findtext("link") or "").strip()
        a_tag = t_el.find("a") if t_el is not None else None
        if a_tag is not None and a_tag.get("href"):          # CMS-style titles
            link = urljoin(url, a_tag.get("href"))
        elif not link and it.find(A + "link") is not None:
            link = it.find(A + "link").get("href", "")

        # Google News puts the real publisher in <source>; strip " - Publisher" from title
        src = feed_title
        src_el = it.find("source")
        if src_el is not None and _text(src_el):
            src = _text(src_el)
            if title.endswith(" - " + src):
                title = title[: -len(src) - 3].strip()

        desc = unescape(re.sub(r"<[^>]+>", " ", it.findtext("description")
                               or it.findtext(A + "summary") or ""))
        desc = " ".join(desc.split())[:300]
        if desc.lower().startswith(title.lower()[:40]):        # Google News repeats the title
            desc = ""

        dt = None
        cr = it.find(DCNS + "creator")                       # CMS hides the date here
        if cr is not None and cr.find("time") is not None:
            dt = parse_dt(cr.find("time").get("datetime"))
        dt = dt or parse_dt(it.findtext("pubDate") or it.findtext(DCNS + "date")
                            or it.findtext(A + "updated") or it.findtext(A + "published"))

        if title and dt:                                     # undated stories are dropped
            out.append({"title": title, "source": src.replace("Google News", "").strip(" -") or src,
                        "url": link or url, "published": dt, "description": desc})
    return out, None


def _title_key(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())[:70]


def fetch_all(urls, workers=24):
    with ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(fetch_one, urls))
    stories, failed, seen_url, seen_title = [], [], set(), set()
    for url, (items, err) in zip(urls, results):
        if err:
            failed.append({"url": url, "error": err})
            continue
        for s in items:
            tk = _title_key(s["title"])
            if s["url"] in seen_url or tk in seen_title:
                continue
            seen_url.add(s["url"]); seen_title.add(tk)
            stories.append(s)
    return stories, failed


# ----------------------------- GEMINI CURATION -----------------------------
_client = None


def gemini_client():
    global _client
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    if _client is None:
        from google import genai
        _client = genai.Client(api_key=key)
    return _client


def _curate_batch(client, model, prefs, batch):
    from google.genai import types
    items = [{"id": i, "title": s["title"], "source": s["source"],
              "snippet": s["description"]} for i, s in enumerate(batch)]
    prompt = f"""You are a news curator. Filter and summarize these articles for the reader.

PREFERENCES:
{prefs}

Return ONLY a JSON array with the relevant articles, each shaped as:
{{"id": <int>, "score": <1-10 relevance>, "topic": "<short topic label, 1-3 words>",
  "summary": "<2 sentences, plain language, say why it matters>"}}
Leave out irrelevant articles, duplicates and advertising. Use only the information given.

ARTICLES:
{json.dumps(items, ensure_ascii=False)}
"""
    resp = client.models.generate_content(
        model=model, contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2))
    results = json.loads(resp.text)
    if isinstance(results, dict):
        results = results.get("articles") or results.get("results") or []
    picked = []
    for res in results:
        idx = res.get("id")
        if isinstance(idx, int) and 0 <= idx < len(batch):
            picked.append({**batch[idx],
                           "score": float(res.get("score", 0) or 0),
                           "topic": (res.get("topic") or "General")[:40],
                           "summary": res.get("summary", "")})
    return picked


def curate(stories, prefs, batch_size=40):
    """Returns (stories, used_ai). Falls back to recency ranking without a key."""
    client = gemini_client()
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    if client is None or not stories:
        return fallback_rank(stories), False
    batches = [stories[i:i + batch_size] for i in range(0, len(stories), batch_size)]
    picked, errors = [], 0

    def run(b):
        try:
            return _curate_batch(client, model, prefs, b)
        except Exception as e:
            print("Gemini batch failed:", str(e)[:200])
            return None

    with ThreadPoolExecutor(min(5, len(batches))) as ex:
        for res in ex.map(run, batches):
            if res is None:
                errors += 1
            else:
                picked += res
    if errors == len(batches):
        return fallback_rank(stories), False
    picked.sort(key=lambda x: (x["score"], x["published"]), reverse=True)
    return picked, True


def fallback_rank(stories):
    now = datetime.now(timezone.utc)
    out = []
    for s in stories:
        age_h = max(0.0, (now - s["published"]).total_seconds() / 3600)
        out.append({**s, "score": round(max(1.0, 10 - age_h / 3), 1),
                    "topic": "", "summary": s["description"]})
    out.sort(key=lambda x: x["published"], reverse=True)
    return out


def build_prefs(category, focus="", avoid="", query=""):
    prefs = f"I want news about: {category}."
    if query:
        prefs += f" I am specifically searching for: {query}."
    if focus:
        prefs += f" Give extra weight to: {focus}."
    if avoid:
        prefs += f" Ignore: {avoid}."
    return prefs


# ----------------------------- SERIALISE -----------------------------
def to_json(s):
    return {**s, "published": s["published"].isoformat()}


def from_json(s):
    return {**s, "published": datetime.fromisoformat(s["published"])}


# ----------------------------- EMAIL HTML -----------------------------
CSS = """
body{margin:0;background:#eef1f0;font-family:'IBM Plex Sans','Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#16232b;line-height:1.55}
.wrap{max-width:680px;margin:0 auto;padding:24px 16px}
.card{background:#fff;border:1px solid #dde3e1;border-radius:10px;overflow:hidden}
.mast{padding:28px 32px 20px;border-bottom:2px solid #0f6b5c}
.mast h1{margin:0 0 4px;font-family:Georgia,'Times New Roman',serif;font-size:26px;font-weight:600;color:#16232b}
.mast p{margin:0;font-size:13px;color:#5e6b73}
.body{padding:4px 32px 24px}
.cat{margin:26px 0 2px;padding-bottom:6px;border-bottom:1px solid #dde3e1;font-size:13px;font-weight:600;color:#0f6b5c}
.item{padding:14px 0;border-bottom:1px solid #eef1f0}
.item:last-child{border-bottom:0}
.item a{color:#16232b;font-family:Georgia,'Times New Roman',serif;font-size:17px;font-weight:600;text-decoration:none;line-height:1.3}
.meta{margin:4px 0 6px;font-size:12px;color:#5e6b73}
.sum{margin:0;font-size:14px;color:#33434c}
.foot{padding:16px 32px;background:#f6f8f7;border-top:1px solid #dde3e1;font-size:12px;color:#7b878e}
"""


def age_text(dt):
    h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
    return f"{int(h*60)}m ago" if h < 1 else f"{int(h)}h ago" if h < 24 else f"{int(h//24)}d ago"


def render_html(items, title="Daily news digest", subtitle=""):
    now = datetime.now(IST).strftime("%A, %d %B %Y")
    by_cat = {}
    for it in items:
        by_cat.setdefault(it.get("topic") or "Stories", []).append(it)
    sections = []
    for cat, group in by_cat.items():
        rows = ""
        for it in group:
            when = f'{age_text(it["published"])}, {it["published"].astimezone(IST):%d %b %H:%M} IST'
            rows += (f'<div class="item"><a href="{escape(it["url"])}">{escape(it["title"])}</a>'
                     f'<div class="meta">{escape(it["source"])}, {when}</div>'
                     f'<p class="sum">{escape(it.get("summary") or "")}</p></div>')
        sections.append(f'<div class="cat">{escape(cat)}</div>{rows}')
    n_src = len({i["source"] for i in items})
    sub = escape(subtitle) + ". " if subtitle else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>{CSS}</style></head>
<body><div class="wrap"><div class="card">
<div class="mast"><h1>{escape(title)}</h1>
<p>{sub}{now}. {len(items)} stories from {n_src} sources.</p></div>
<div class="body">{''.join(sections)}</div>
<div class="foot">Sent by newsletter. Summaries may be AI-generated; open the source for details. Times in IST.</div>
</div></div></body></html>"""
