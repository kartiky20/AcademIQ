"""macOS notifications from the agenda. Run every 10 minutes by launchd (see scripts/); each reminder fires once.

    uv run python -m academiq.remind            # pre-class reminders (and the 9 pm look-ahead once a day)
    uv run python -m academiq.remind --digest   # morning digest, sent by the daily sync after it loads new mail
    uv run python -m academiq.remind --dry-run  # print instead of notifying
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from academiq import catalog
from academiq.agenda import IST, agenda_view, upcoming
from academiq.db import init, tx

LEAD_MIN = 60  # pre-class reminder this many minutes before start
EVENING_HOUR = 21


def _setting(c, key: str, default: str) -> str:
    r = c.execute("select value from setting where key = ?", (key,)).fetchone()
    return r[0] if r else default


def notify(title: str, subtitle: str, body: str, dry: bool) -> None:
    if dry:
        print(f"── {title} | {subtitle}\n{body}\n")
        return
    script = ['on run argv', 'display notification (item 3 of argv) with title (item 1 of argv) subtitle (item 2 of argv) sound name "Glass"',
              'end run']
    args = ["osascript", *[a for s in script for a in ("-e", s)], title, subtitle, body[:240]]
    subprocess.run(args, check=False, capture_output=True)


def _once(c, key: str) -> bool:
    """True the first time a key is seen (then records it)."""
    return c.execute("insert into reminder_log (key) values (?) on conflict do nothing", (key,)).rowcount == 1


def _todo_line(b: dict) -> str:
    parts = []
    if b["plan"]:
        reads = [r["title"] for r in b["plan"]["readings"] if r.get("kind") in ("case", "reading", "listening", "video") and not r.get("optional")]
        if reads:
            parts.append("Read: " + "; ".join(reads[:2]) + (" +more" if len(reads) > 2 else ""))
    for it in b["items"]:
        parts.append(f"{it['kind'].title()}: {it['title']}")
    if b["plan"] and b["plan"].get("deliverable"):
        parts.append("Due: " + b["plan"]["deliverable"])
    if b["cp"]["weight"]:
        parts.append(f"CP {b['cp']['weight']:g}%")
    return " · ".join(parts) or "No reading listed. Skim last session's slides."


def _session(b: dict) -> str:
    if not b["session"]:
        return ""
    return f"S{b['session']}" + ("" if b["sessionConfirmed"] else "?")


def pre_class(now: datetime, dry: bool) -> int:
    sent = 0
    with tx() as c:
        lead = int(_setting(c, "reminder_lead_min", str(LEAD_MIN)))
        for b in upcoming(c, now, days=1):
            at = datetime.fromisoformat(b["at"]).replace(tzinfo=IST)
            if now < at <= now + timedelta(minutes=lead) and _once(c, f"class:{b['code']}:{b['at']}"):
                title = f"{catalog.name(c, b['code'], short=True)} {_session(b)} at {b['start']} · {b['room'] or ''}".strip()
                sub = (b["plan"]["title"] if b["plan"] else b["name"])[:80]
                notify(title, sub, _todo_line(b), dry)
                sent += 1
        if now.hour == EVENING_HOUR and _once(c, f"evening:{now.date()}"):
            tomorrow = [b for b in upcoming(c, now, days=2) if b["date"] == (now.date() + timedelta(days=1)).isoformat()]
            if tomorrow:
                body = "\n".join(f"{b['start']} {catalog.name(c, b['code'], short=True)} {_session(b)}: {_todo_line(b)}" for b in tomorrow)
                notify(f"Tomorrow: {len(tomorrow)} class{'es' if len(tomorrow) > 1 else ''}", "Prep tonight", body, dry)
                sent += 1
    return sent


def digest(now: datetime, dry: bool) -> None:
    with tx() as c:
        v = agenda_view(c, now)
        if not dry and not _once(c, f"digest:{now.date()}"):
            return
        codes = {b["code"] for b in v["classes"]} | {d["course_code"] for d in v["deadlines"] if d["course_code"]}
        names = {code: catalog.name(c, code, short=True) for code in codes}
    today = [b for b in v["classes"] if b["date"] == now.date().isoformat()]
    soon = [d for d in v["deadlines"] if d["needBy"] and d["needBy"] <= (now + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")]
    lines = [f"{b['start']} {names[b['code']]} {_session(b)}: {_todo_line(b)}" for b in today] or ["No classes today."]
    if soon:
        lines.append(f"{len(soon)} due in 3 days: " + "; ".join(f"{names.get(d['course_code'], '')} {d['title']}".strip() for d in soon[:3]))
    sync = v["lastSync"]
    if sync:
        at = datetime.fromisoformat(sync["finished_at"]).replace(tzinfo=ZoneInfo("UTC")).astimezone(IST)
        sub = f"Synced {at:%H:%M} · {sync['new_items']} new"
    else:
        sub = "Not synced yet"
    notify("AcademIQ · today", sub, "\n".join(lines), dry)


def main() -> None:
    init()
    dry = "--dry-run" in sys.argv
    now = datetime.now(IST)
    if "--digest" in sys.argv:
        digest(now, dry)
    else:
        pre_class(now, dry)


if __name__ == "__main__":
    main()
