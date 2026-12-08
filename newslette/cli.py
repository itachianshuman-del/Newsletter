#!/usr/bin/env python3
"""Command-line digest, same idea as the original newsletter.py.

    python cli.py --category Technology --region IN --hours 24 --stories 10
    python cli.py --category "Data & Analytics" --email you@example.com
"""
import argparse, webbrowser
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from core import feeds as F
from core import news as N
from core import platform as P


def main():
    ap = argparse.ArgumentParser(description="newsletter command-line digest")
    ap.add_argument("--category", default="Top Stories", choices=list(F.CATEGORIES))
    ap.add_argument("--region", default="IN", help="IN, US, GB, AU, CA, SG, IE, NZ, ZA, MY or PUB")
    ap.add_argument("--hours", type=int, default=24)
    ap.add_argument("--stories", type=int, default=10)
    ap.add_argument("--query", default="", help="optional search terms")
    ap.add_argument("--no-ai", action="store_true", help="skip Gemini, rank by time")
    ap.add_argument("--email", default="", help="comma-separated recipients")
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()

    print(f"Fetching {len(F.feeds_for(a.category, a.region, a.hours, a.query))} feeds for {a.category}...")
    d = P.build_digest(a.category, a.region, a.hours, a.query, not a.no_ai, fresh=True)
    print(f"{d['feeds']['ok']} feeds worked, {d['feeds']['failed']} failed. "
          f"{d['fetched']} fresh stories, AI used: {d['used_ai']}.")
    items = [N.from_json(s) for s in d["stories"][: a.stories]]
    if not items:
        print("Nothing found. Try a longer window with --hours 48.")
        return

    out = Path("digests"); out.mkdir(exist_ok=True)
    path = out / f"digest_{datetime.now():%Y%m%d_%H%M}.html"
    path.write_text(N.render_html(items, f"{a.category} briefing"), encoding="utf-8")
    print("Saved", path.resolve())

    if a.email:
        to = P.clean_recipients(a.email, 50)
        P.send_email(path.read_text(encoding="utf-8"), to, f"{a.category} briefing, {datetime.now():%d %b %Y}")
        print("Email sent to", ", ".join(to))
    if not a.no_open:
        webbrowser.open(path.resolve().as_uri())


if __name__ == "__main__":
    main()
