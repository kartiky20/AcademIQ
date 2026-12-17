"""WhatsApp pass: pick up cases/readings shared as files in the Term VI class groups.

Reads WhatsApp Desktop's local store READ-ONLY (never writes to it, never sends anything). Only groups whose name
starts with the configured prefix (setting `whatsapp_group_prefix`, default "T6:") are opened; personal chats are never
read. Each PDF/PPT(X) is matched to a session of that course's plan by the words in its caption and title, then copied
into data/materials/<course>/ and extracted through `register`, so the daily Gmail pass can summarise it.

Usage: python -m academiq.ingest.whatsapp [--days N] [--dry-run]
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from academiq.db import current_term, init, tx
from academiq.ingest.register import register

WA_DIR = Path.home() / "Library/Group Containers/group.net.whatsapp.WhatsApp.shared"
WA_DB = WA_DIR / "ChatStorage.sqlite"
APPLE_EPOCH = 978307200  # WhatsApp stores dates as seconds since 2001-01-01
DOC_TYPE = 8
FILE_EXT = (".pdf", ".pptx", ".ppt")
STOP = {"case", "cases", "reading", "the", "and", "for", "with", "from", "india", "indian", "india's", "hbs", "imb",
        "part", "revisited", "group", "journey", "into", "notes", "note", "slides", "session", "chapter", "pdf"}
LINK = re.compile(r"https?://\S+")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9'&.-]{2,}", (text or "").lower()) if w not in STOP}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _courses(c) -> list[dict]:
    term = current_term(c)
    out = []
    for r in c.execute("select code, name from course where term = ? and enrolment = 'confirmed'", (term,)):
        plan = []
        for s in c.execute("select session_no, readings from session_plan where course_code = ? order by session_no", (r["code"],)):
            for rd in json.loads(s["readings"] or "[]"):
                plan.append({"session": s["session_no"], "title": rd["title"], "kind": rd.get("kind", "reading")})
        out.append({"code": r["code"], "name": r["name"], "plan": plan})
    return out


def _course_for_group(group: str, prefix: str, courses: list[dict]) -> dict | None:
    g = _norm(group[len(prefix):])
    best, score = None, 0.0
    for co in courses:
        n = _norm(co["name"])
        if g == n or g in n or n in g:
            return co
        gw, nw = set(g.split()), set(n.split())
        s = len(gw & nw) / max(len(nw), 1)
        if s > score:
            best, score = co, s
    return best if score >= 0.6 else None


def _match_session(text: str, plan: list[dict]) -> dict | None:
    """Pick the plan reading whose distinctive words best overlap the caption/title. Words that appear in many sessions'
    readings count for less; on a tie the earliest session wins (later sessions often 'revisit' the same case)."""
    words = _words(text)
    if not words or not plan:
        return None
    df: dict[str, int] = {}
    for p in plan:
        for w in _words(p["title"]):
            df[w] = df.get(w, 0) + 1
    best, best_score = None, 0.0
    for p in plan:
        score = sum(1 / df[w] for w in _words(p["title"]) & words)
        if score > best_score:
            best, best_score = p, score
    return best if best_score >= 0.5 else None


def _safe(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[/\\:*?"<>|]+', " ", title)).strip()[:150]


def scan(days: int = 30, dry_run: bool = False) -> dict:
    if not WA_DB.exists():
        return {"status": "skipped: WhatsApp Desktop store not found", "files": [], "links": [], "unmatched": []}
    init()
    with tx() as c:
        prefix = (c.execute("select value from setting where key = 'whatsapp_group_prefix'").fetchone() or ["T6:"])[0]
        courses = _courses(c)
        known = {r[0] for r in c.execute("select source_id from material where source_id like 'whatsapp:%'")}

    wa = sqlite3.connect(f"file:{WA_DB}?mode=ro", uri=True)
    wa.row_factory = sqlite3.Row
    since = datetime.now().timestamp() - APPLE_EPOCH - days * 86400
    rows = wa.execute(
        "select m.Z_PK pk, m.ZSTANZAID stanza, m.ZMESSAGETYPE type, m.ZTEXT text, m.ZMESSAGEDATE ts, s.ZPARTNERNAME grp, "
        "i.ZTITLE ititle, i.ZMEDIALOCALPATH path "
        "from ZWAMESSAGE m join ZWACHATSESSION s on s.Z_PK = m.ZCHATSESSION "
        "left join ZWAMEDIAITEM i on i.ZMESSAGE = m.Z_PK "
        "where s.ZCONTACTJID like '%@g.us' and s.ZPARTNERNAME like ? and m.ZMESSAGEDATE > ? "
        "and (m.ZMESSAGETYPE = ? or m.ZTEXT like '%http%') order by m.ZMESSAGEDATE",
        (prefix + "%", since, DOC_TYPE),
    ).fetchall()
    wa.close()

    manifest, links, unmatched, pending, groups_unmapped = [], [], [], [], set()
    for r in rows:
        co = _course_for_group(r["grp"], prefix, courses)
        if not co:
            groups_unmapped.add(r["grp"])
            continue
        when = datetime.fromtimestamp(r["ts"] + APPLE_EPOCH)
        sid = f"whatsapp:{r['stanza'] or r['pk']}"
        if r["type"] != DOC_TYPE:
            for url in LINK.findall(r["text"] or ""):
                links.append({"course": co["code"], "group": r["grp"], "at": when.isoformat(timespec="minutes"),
                              "url": url, "text": (r["text"] or "")[:160]})
            continue
        if sid in known:
            continue
        caption = " ".join(x for x in (r["text"], r["ititle"]) if x)
        if not r["path"]:
            pending.append({"course": co["code"], "caption": caption, "at": when.isoformat(timespec="minutes")})
            continue
        src = WA_DIR / "Message" / r["path"]
        if src.suffix.lower() not in FILE_EXT:
            continue
        hit = _match_session(caption or src.stem, co["plan"])
        if not hit:
            unmatched.append({"course": co["code"], "caption": caption or src.name, "at": when.isoformat(timespec="minutes")})
            title, kind, session = _safe(caption or src.stem) + src.suffix.lower(), "reading", None
        else:
            title, kind, session = _safe(hit["title"]) + src.suffix.lower(), hit["kind"], str(hit["session"])
        manifest.append({"course": co["code"], "title": title, "kind": kind, "session": session, "file": str(src),
                         "source": {"id": sid, "url": None, "sender": f"WhatsApp: {r['grp']}",
                                    "subject": caption or src.name, "sent_at": when.isoformat(timespec="seconds")}})

    report = [] if dry_run else register(manifest)
    return {"status": "ok", "prefix": prefix, "files": [{**{k: m[k] for k in ("course", "title", "session")},
                                                          "caption": m["source"]["subject"]} for m in manifest],
            "registered": report, "pending_download": pending, "unmatched": unmatched, "links": links,
            "groups_unmapped": sorted(groups_unmapped)}


def main() -> None:
    args = sys.argv[1:]
    days = int(args[args.index("--days") + 1]) if "--days" in args else 30
    print(json.dumps(scan(days, "--dry-run" in args), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
