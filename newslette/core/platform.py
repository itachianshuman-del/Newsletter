"""Storage, auth, email, schedules and the digest pipeline."""
import hashlib, hmac, json, os, re, secrets, smtplib, ssl, threading, time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

from . import feeds as F
from . import news as N

# ============================== STORAGE ==============================
class LocalStore:
    """JSON file store for local development (no Redis needed)."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _load(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def get(self, key):
        with self.lock:
            row = self._load().get(key)
        if not row:
            return None
        if row.get("exp") and row["exp"] < time.time():
            return None
        return row["v"]

    def set(self, key, value, ex=None):
        with self.lock:
            data = self._load()
            data[key] = {"v": value, "exp": time.time() + ex if ex else None}
            self._save(data)

    def delete(self, key):
        with self.lock:
            data = self._load()
            data.pop(key, None)
            self._save(data)

    def keys(self, prefix):
        with self.lock:
            return [k for k in self._load() if k.startswith(prefix)]


class RedisStore:
    """Upstash Redis over REST (works from Vercel serverless functions)."""

    def __init__(self, url, token):
        from upstash_redis import Redis
        self.r = Redis(url=url, token=token)

    def get(self, key):
        raw = self.r.get(key)
        return json.loads(raw) if raw else None

    def set(self, key, value, ex=None):
        if ex:
            self.r.set(key, json.dumps(value), ex=int(ex))
        else:
            self.r.set(key, json.dumps(value))

    def delete(self, key):
        self.r.delete(key)

    def keys(self, prefix):
        out, cursor = [], 0
        while True:
            cursor, batch = self.r.scan(cursor, match=prefix + "*", count=200)
            out += batch
            if int(cursor) == 0:
                return out


_store = None


def store():
    global _store
    if _store is None:
        url = os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("KV_REST_API_URL")
        tok = os.getenv("UPSTASH_REDIS_REST_TOKEN") or os.getenv("KV_REST_API_TOKEN")
        if url and tok:
            _store = RedisStore(url, tok)
        else:
            # Vercel's file system is read-only except /tmp (and /tmp is wiped).
            path = "/tmp/newsletter_store.json" if os.getenv("VERCEL") else "data/store.json"
            if os.getenv("VERCEL"):
                print("WARNING: no Redis configured; data will not persist on Vercel.")
            _store = LocalStore(path)
    return _store


# ============================== AUTH ==============================
ROLES = ("admin", "user")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000)
    return f"pbkdf2${salt}${dk.hex()}"


def verify_pw(pw, stored):
    try:
        _, salt, _ = stored.split("$")
        return hmac.compare_digest(hash_pw(pw, salt), stored)
    except Exception:
        return False


def jwt_secret():
    s = os.getenv("JWT_SECRET", "")
    if not s:
        print("WARNING: JWT_SECRET not set; using an insecure development secret.")
        s = "dev-only-change-me"
    return s


def make_token(email):
    import jwt
    return jwt.encode({"sub": email, "exp": int(time.time()) + 7 * 86400}, jwt_secret(), "HS256")


def read_token(token):
    import jwt
    try:
        return jwt.decode(token, jwt_secret(), algorithms=["HS256"])["sub"]
    except Exception:
        return None


def get_user(email):
    return store().get(f"user:{email.lower()}")


def save_user(u):
    store().set(f"user:{u['email'].lower()}", u)


def public_user(u):
    return {k: u.get(k) for k in ("email", "name", "role", "created_at", "prefs")}


def ensure_admin():
    """Create the first admin from ADMIN_EMAIL / ADMIN_PASSWORD if missing."""
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    pw = os.getenv("ADMIN_PASSWORD", "")
    if email and pw and not get_user(email):
        save_user({"email": email, "name": "Admin", "role": "admin",
                   "password": hash_pw(pw), "created_at": now_iso(), "prefs": {}})


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ============================== EMAIL ==============================
def send_email(html, recipients, subject):
    sender = os.getenv("GMAIL_ADDRESS", "").strip()
    pw = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    if not sender or not pw:
        raise RuntimeError("Email is not set up. Add GMAIL_ADDRESS and GMAIL_APP_PASSWORD.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f'{os.getenv("EMAIL_FROM_NAME", "newsletter")} <{sender}>'
    msg["To"] = sender
    msg["Bcc"] = ", ".join(recipients)            # recipients don't see each other
    msg.set_content("Your digest is attached, and shown below in HTML-capable email apps.")
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(sender, pw)
        s.send_message(msg)


def clean_recipients(raw, limit):
    items = raw if isinstance(raw, list) else re.split(r"[,\s;]+", raw or "")
    out = []
    for r in items:
        r = r.strip().lower()
        if r and EMAIL_RE.match(r) and r not in out:
            out.append(r)
    if not out:
        raise ValueError("Add at least one valid email address.")
    if len(out) > limit:
        raise ValueError(f"You can send to at most {limit} recipients.")
    return out


# ============================== DIGEST PIPELINE ==============================
CACHE_SECONDS = int(os.getenv("CACHE_SECONDS", "600"))


def _key(*parts):
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:20]


def build_digest(category, region="IN", hours=24, query="", use_ai=True,
                 focus="", avoid="", fresh=False):
    """Returns dict with stories (json-ready), trends and fetch stats."""
    if category not in F.CATEGORIES:
        category = "Top Stories"
    hours = max(1, min(168, int(hours)))
    query = (query or "").strip()[:80]
    st = store()
    raw_key = "cache:raw:" + _key(category, region, hours, query.lower())
    cur_key = "cache:cur:" + _key(raw_key, use_ai, focus, avoid)

    if not fresh:
        hit = st.get(cur_key)
        if hit:
            hit["cached"] = True
            return hit

    raw = None if fresh else st.get(raw_key)
    if raw:
        stories = [N.from_json(s) for s in raw["stories"]]
        failed, n_feeds = raw["failed"], raw["n_feeds"]
    else:
        urls = F.feeds_for(category, region, hours, query)
        stories, failed = N.fetch_all(urls)
        n_feeds = len(urls)
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        stories = [s for s in stories if s["published"] >= cutoff]
        if query:
            q = query.lower()
            matched = [s for s in stories if q in (s["title"] + " " + s["description"]).lower()]
            stories = matched or stories
        stories.sort(key=lambda s: s["published"], reverse=True)
        stories = stories[:200]
        st.set(raw_key, {"stories": [N.to_json(s) for s in stories],
                         "failed": failed, "n_feeds": n_feeds}, ex=CACHE_SECONDS)
        st.set(f"health:{category}", {"checked_at": now_iso(), "region": region,
                                      "total": n_feeds, "failed": failed}, ex=7 * 86400)

    prefs = N.build_prefs(category, focus, avoid, query)
    if use_ai:
        curated, used_ai = N.curate(stories, prefs)
    else:
        curated, used_ai = N.fallback_rank(stories), False

    result = {
        "category": category, "region": region, "hours": hours, "query": query,
        "generated_at": now_iso(), "used_ai": used_ai, "cached": False,
        "feeds": {"total": n_feeds, "failed": len(failed), "ok": n_feeds - len(failed)},
        "fetched": len(stories),
        "stories": [N.to_json(s) for s in curated],
    }
    st.set(cur_key, result, ex=CACHE_SECONDS)
    return result


# ============================== SCHEDULES ==============================
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
GRACE_MIN = int(os.getenv("SCHEDULE_GRACE_MINUTES", "120"))


def _target_today(s, now_utc):
    tz = ZoneInfo(s.get("timezone") or "Asia/Kolkata")
    local = now_utc.astimezone(tz)
    hh, mm = map(int, s["time"].split(":"))
    return local, local.replace(hour=hh, minute=mm, second=0, microsecond=0)


def is_due(s, now_utc=None):
    if not s.get("enabled", True):
        return False
    now_utc = now_utc or datetime.now(timezone.utc)
    local, target = _target_today(s, now_utc)
    if target > local or DAYS[target.weekday()] not in s.get("days", DAYS):
        return False
    if (local - target).total_seconds() > GRACE_MIN * 60:
        return False
    last = s.get("last_run")
    return not (last and datetime.fromisoformat(last) >= target)


def next_run(s, now_utc=None):
    if not s.get("enabled", True):
        return None
    now_utc = now_utc or datetime.now(timezone.utc)
    local, target = _target_today(s, now_utc)
    for add in range(0, 8):
        t = target + timedelta(days=add)
        if DAYS[t.weekday()] not in s.get("days", DAYS):
            continue
        if t > local or (add == 0 and is_due(s, now_utc)):
            return t.isoformat()
    return None


def list_schedules():
    st = store()
    out = [st.get(k) for k in st.keys("schedule:")]
    out = [s for s in out if s]
    for s in out:
        s["next_run"] = next_run(s)
    return sorted(out, key=lambda s: s.get("time", ""))


def run_schedule(s, triggered_by="cron"):
    st = store()
    started = now_iso()
    try:
        d = build_digest(s["category"], s.get("region", "IN"), s.get("hours", 24),
                         s.get("query", ""), s.get("use_ai", True), fresh=True)
        items = [N.from_json(x) for x in d["stories"][: int(s.get("limit", 10))]]
        if not items:
            raise RuntimeError("No stories matched in this window.")
        title = s.get("name") or f'{s["category"]} digest'
        html = N.render_html(items, title, f'{s["category"]}, {F.REGIONS.get(s.get("region"), ("All",))[0]}')
        send_email(html, s["recipients"], f"{title}, {datetime.now(N.IST):%d %b %Y}")
        status, detail = "sent", f"{len(items)} stories to {len(s['recipients'])} recipients"
    except Exception as e:
        status, detail = "failed", str(e)[:200]
    s["last_run"] = started
    s["last_status"] = status
    s["last_detail"] = detail
    s.pop("next_run", None)
    st.set(f"schedule:{s['id']}", s)
    log = st.get("runs") or []
    log.insert(0, {"schedule_id": s["id"], "name": s.get("name"), "at": started,
                   "status": status, "detail": detail, "by": triggered_by})
    st.set("runs", log[:100])
    return status, detail
