"""newsletter API (FastAPI). Runs on Vercel as a Python function and locally with uvicorn."""
import os, sys, uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from core import feeds as F
from core import news as N
from core import platform as P

app = FastAPI(title="newsletter API")


@app.exception_handler(ValueError)
async def value_error(_: Request, e: ValueError):
    return JSONResponse({"detail": str(e)}, status_code=400)


# ----------------------------- auth helpers -----------------------------
def current_user(authorization: str = Header(default="")):
    P.ensure_admin()
    token = authorization.removeprefix("Bearer ").strip()
    email = P.read_token(token) if token else None
    user = P.get_user(email) if email else None
    if not user:
        raise HTTPException(401, "Sign in to continue.")
    return user


def admin_only(user=Depends(current_user)):
    if user.get("role") != "admin":
        raise HTTPException(403, "Only admins can do this.")
    return user


# ----------------------------- models -----------------------------
class Login(BaseModel):
    email: str
    password: str


class Register(Login):
    name: str = ""


class DigestReq(BaseModel):
    category: str = "Top Stories"
    region: str = "IN"
    hours: int = 24
    query: str = ""
    use_ai: bool = True
    fresh: bool = False


class EmailStory(BaseModel):
    title: str = Field(max_length=400)
    url: str = Field(max_length=2000)
    source: str = Field(max_length=200)
    published: str
    summary: str = Field(default="", max_length=1200)
    topic: str = Field(default="", max_length=60)


class EmailReq(BaseModel):
    recipients: List[str] | str
    subject: str = Field(default="", max_length=150)
    title: str = Field(default="", max_length=120)
    stories: List[EmailStory]


class Prefs(BaseModel):
    category: Optional[str] = None
    region: Optional[str] = None
    hours: Optional[int] = None
    use_ai: Optional[bool] = None


class PasswordReq(BaseModel):
    current: str
    new: str = Field(min_length=8)


class UserCreate(BaseModel):
    email: str
    password: str = Field(min_length=8)
    name: str = ""
    role: str = "user"


class UserPatch(BaseModel):
    role: Optional[str] = None
    name: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=8)


class Schedule(BaseModel):
    name: str = Field(max_length=80)
    category: str
    region: str = "IN"
    hours: int = 24
    limit: int = Field(default=10, ge=1, le=40)
    query: str = ""
    use_ai: bool = True
    time: str = Field(pattern=r"^\d{2}:\d{2}$")
    timezone: str = "Asia/Kolkata"
    days: List[str] = P.DAYS
    recipients: List[str] | str
    enabled: bool = True


# ----------------------------- auth -----------------------------
@app.post("/api/auth/login")
def login(body: Login):
    P.ensure_admin()
    user = P.get_user(body.email.strip())
    if not user or not P.verify_pw(body.password, user["password"]):
        raise HTTPException(401, "That email and password don't match.")
    return {"token": P.make_token(user["email"]), "user": P.public_user(user)}


@app.post("/api/auth/register")
def register(body: Register):
    if os.getenv("ALLOW_SIGNUP", "false").lower() != "true":
        raise HTTPException(403, "Sign-up is closed. Ask an admin to add you.")
    email = body.email.strip().lower()
    if not P.EMAIL_RE.match(email) or len(body.password) < 8:
        raise HTTPException(400, "Use a valid email and a password of 8+ characters.")
    if P.get_user(email):
        raise HTTPException(409, "An account with this email already exists.")
    user = {"email": email, "name": body.name.strip() or email.split("@")[0], "role": "user",
            "password": P.hash_pw(body.password), "created_at": P.now_iso(), "prefs": {}}
    P.save_user(user)
    return {"token": P.make_token(email), "user": P.public_user(user)}


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return P.public_user(user)


@app.put("/api/me/prefs")
def save_prefs(body: Prefs, user=Depends(current_user)):
    user["prefs"] = {**(user.get("prefs") or {}), **body.model_dump(exclude_none=True)}
    P.save_user(user)
    return P.public_user(user)


@app.put("/api/me/password")
def change_password(body: PasswordReq, user=Depends(current_user)):
    if not P.verify_pw(body.current, user["password"]):
        raise HTTPException(400, "Your current password is incorrect.")
    user["password"] = P.hash_pw(body.new)
    P.save_user(user)
    return {"ok": True}


# ----------------------------- news -----------------------------
@app.get("/api/catalog")
def catalog():
    return F.catalog()


@app.post("/api/digest")
def digest(body: DigestReq, user=Depends(current_user)):
    return P.build_digest(body.category, body.region, body.hours, body.query,
                          body.use_ai, fresh=body.fresh)


@app.post("/api/email")
def email_digest(body: EmailReq, user=Depends(current_user)):
    is_admin = user.get("role") == "admin"
    recipients = P.clean_recipients(body.recipients, 50 if is_admin else 5)
    if not body.stories:
        raise HTTPException(400, "There are no stories to send.")
    if len(body.stories) > 50:
        raise HTTPException(400, "Send at most 50 stories at a time.")

    if not is_admin:                                   # 20 emails per user per day
        key = f"rl:email:{user['email']}:{datetime.now(timezone.utc):%Y%m%d}"
        used = P.store().get(key) or 0
        if used >= 20:
            raise HTTPException(429, "You have reached today's limit of 20 emails.")
        P.store().set(key, used + 1, ex=86400)

    items = [N.from_json(s.model_dump()) for s in body.stories]
    title = body.title or "Your news digest"
    html = N.render_html(items, title)
    try:
        P.send_email(html, recipients, body.subject or f"{title}, {datetime.now(N.IST):%d %b %Y}")
    except Exception as e:
        raise HTTPException(502, f"Email failed: {str(e)[:160]}")
    return {"sent_to": recipients, "stories": len(items)}


# ----------------------------- users (admin) -----------------------------
@app.get("/api/users")
def list_users(_=Depends(admin_only)):
    st = P.store()
    users = [st.get(k) for k in st.keys("user:")]
    return sorted([P.public_user(u) for u in users if u], key=lambda u: u["email"])


@app.post("/api/users")
def create_user(body: UserCreate, _=Depends(admin_only)):
    email = body.email.strip().lower()
    if not P.EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    if body.role not in P.ROLES:
        raise HTTPException(400, "Role must be admin or user.")
    if P.get_user(email):
        raise HTTPException(409, "A user with this email already exists.")
    user = {"email": email, "name": body.name.strip() or email.split("@")[0], "role": body.role,
            "password": P.hash_pw(body.password), "created_at": P.now_iso(), "prefs": {}}
    P.save_user(user)
    return P.public_user(user)


@app.patch("/api/users/{email}")
def update_user(email: str, body: UserPatch, admin=Depends(admin_only)):
    user = P.get_user(email)
    if not user:
        raise HTTPException(404, "User not found.")
    if body.role:
        if body.role not in P.ROLES:
            raise HTTPException(400, "Role must be admin or user.")
        if user["email"] == admin["email"] and body.role != "admin":
            raise HTTPException(400, "You can't remove your own admin role.")
        user["role"] = body.role
    if body.name is not None:
        user["name"] = body.name.strip()
    if body.password:
        user["password"] = P.hash_pw(body.password)
    P.save_user(user)
    return P.public_user(user)


@app.delete("/api/users/{email}")
def delete_user(email: str, admin=Depends(admin_only)):
    if email.lower() == admin["email"]:
        raise HTTPException(400, "You can't delete your own account.")
    P.store().delete(f"user:{email.lower()}")
    return {"ok": True}


# ----------------------------- schedules (admin) -----------------------------
def _validate_schedule(body: Schedule):
    data = body.model_dump()
    data["recipients"] = P.clean_recipients(body.recipients, 50)
    if body.category not in F.CATEGORIES:
        raise HTTPException(400, "Unknown category.")
    days = [d for d in body.days if d in P.DAYS]
    if not days:
        raise HTTPException(400, "Pick at least one day.")
    data["days"] = days
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(body.timezone)
    except Exception:
        raise HTTPException(400, "Unknown time zone.")
    return data


@app.get("/api/schedules")
def get_schedules(_=Depends(admin_only)):
    return P.list_schedules()


@app.post("/api/schedules")
def create_schedule(body: Schedule, admin=Depends(admin_only)):
    data = _validate_schedule(body)
    data.update(id=uuid.uuid4().hex[:10], created_by=admin["email"], created_at=P.now_iso(),
                last_run=None, last_status=None)
    P.store().set(f"schedule:{data['id']}", data)
    data["next_run"] = P.next_run(data)
    return data


@app.put("/api/schedules/{sid}")
def update_schedule(sid: str, body: Schedule, _=Depends(admin_only)):
    old = P.store().get(f"schedule:{sid}")
    if not old:
        raise HTTPException(404, "Schedule not found.")
    data = {**old, **_validate_schedule(body)}
    P.store().set(f"schedule:{sid}", data)
    data["next_run"] = P.next_run(data)
    return data


@app.delete("/api/schedules/{sid}")
def delete_schedule(sid: str, _=Depends(admin_only)):
    P.store().delete(f"schedule:{sid}")
    return {"ok": True}


@app.post("/api/schedules/{sid}/run")
def run_now(sid: str, admin=Depends(admin_only)):
    s = P.store().get(f"schedule:{sid}")
    if not s:
        raise HTTPException(404, "Schedule not found.")
    status, detail = P.run_schedule(s, triggered_by=admin["email"])
    return {"status": status, "detail": detail}


@app.get("/api/admin/runs")
def runs(_=Depends(admin_only)):
    return P.store().get("runs") or []


@app.get("/api/admin/health")
def health(_=Depends(admin_only)):
    st = P.store()
    out = {}
    for name in F.CATEGORIES:
        out[name] = st.get(f"health:{name}")
    return {"catalog": F.catalog(), "health": out}


@app.post("/api/admin/health/{category}")
def check_health(category: str, region: str = "IN", _=Depends(admin_only)):
    if category not in F.CATEGORIES:
        raise HTTPException(404, "Unknown category.")
    urls = F.feeds_for(category, region, 24)
    _, failed = N.fetch_all(urls)
    row = {"checked_at": P.now_iso(), "region": region, "total": len(urls), "failed": failed}
    P.store().set(f"health:{category}", row, ex=7 * 86400)
    return row


# ----------------------------- cron -----------------------------
@app.get("/api/cron")
def cron(authorization: str = Header(default="")):
    secret = os.getenv("CRON_SECRET", "")
    if not secret or authorization != f"Bearer {secret}":
        raise HTTPException(401, "Invalid cron secret.")
    ran = []
    for s in P.list_schedules():
        if P.is_due(s):
            status, detail = P.run_schedule(s)
            ran.append({"id": s["id"], "name": s.get("name"), "status": status, "detail": detail})
    return {"checked_at": P.now_iso(), "ran": ran}


@app.get("/api/health")
def ping():
    return {"ok": True, "ai": bool(os.getenv("GEMINI_API_KEY")),
            "email": bool(os.getenv("GMAIL_ADDRESS") and os.getenv("GMAIL_APP_PASSWORD")),
            "storage": type(P.store()).__name__}


# Local development: serve the frontend from /public (Vercel serves it from its CDN)
PUBLIC = ROOT / "public"
if PUBLIC.is_dir() and not os.getenv("VERCEL"):
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=PUBLIC, html=True), name="public")
