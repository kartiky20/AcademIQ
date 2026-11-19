"""Exam-prep state: Leitner spaced repetition for flashcards, mock attempts, and preparation level derived from both.

Leitner boxes with short intervals suited to an exam days away: box 1 → again this session, 2 → +1 day,
3 → +2 days, 4 → +4 days, 5 = mastered. 'Again' sends a card to box 1; 'good' moves up one box; 'easy' moves up two.
Mastery = share of cards in box ≥ 4. Preparation level = 0.6 × mastery + 0.4 × latest mock % (mock optional).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

INTERVAL_DAYS = {1: 0, 2: 1, 3: 2, 4: 4, 5: 30}


def cards(c: sqlite3.Connection, code: str) -> list[dict]:
    r = c.execute("select body_md from derived where course_code = ? and kind = 'flashcards' order by id desc limit 1", (code,)).fetchone()
    return json.loads(r["body_md"]) if r else []


def state(c: sqlite3.Connection, code: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    deck = cards(c, code)
    rev = {r["card_idx"]: dict(r) for r in c.execute("select * from card_review where course_code = ?", (code,))}
    out, due, boxes = [], [], {b: 0 for b in range(1, 6)}
    for i, card in enumerate(deck):
        r = rev.get(i, {"box": 1, "due_at": None, "reviews": 0, "lapses": 0})
        boxes[r["box"]] += 1
        is_due = r["due_at"] is None or datetime.fromisoformat(r["due_at"]) <= now
        item = {"idx": i, **card, "box": r["box"], "reviews": r["reviews"], "lapses": r["lapses"], "due": is_due}
        out.append(item)
        if is_due and r["box"] < 5:
            due.append(i)
    n = len(deck) or 1
    mastery = sum(v for b, v in boxes.items() if b >= 4) / n
    seen = sum(1 for i in range(len(deck)) if i in rev) / n
    mock = c.execute(
        "select score_pct, started_at from mock_attempt where course_code = ? and kind = 'mock' and score_pct is not null "
        "order by started_at desc limit 1",
        (code,),
    ).fetchone()
    by_topic: dict[str, dict] = {}
    for it in out:
        t = by_topic.setdefault(it["t"], {"topic": it["t"], "cards": 0, "mastered": 0, "lapses": 0})
        t["cards"] += 1
        t["mastered"] += it["box"] >= 4
        t["lapses"] += it["lapses"]
    weak = sorted(by_topic.values(), key=lambda t: (t["mastered"] / t["cards"], -t["lapses"]))
    return {
        "cards": out,
        "due": due,
        "boxes": boxes,
        "mastery": round(mastery, 3),
        "seen": round(seen, 3),
        "latestMock": dict(mock) if mock else None,
        "derivedPrep": _blend(mastery, _topic_coverage(c, code), mock["score_pct"] / 100 if mock else None),
        "topics": weak,
    }


def _topic_coverage(c: sqlite3.Connection, code: str) -> float | None:
    r = c.execute("select body_md from derived where course_code = ? and kind = 'learn_guide' order by id desc limit 1", (code,)).fetchone()
    if not r:
        return None
    ids = [t["id"] for t in json.loads(r["body_md"])]
    conf = {x["topic_id"]: x["confidence"] for x in c.execute("select topic_id, confidence from topic_status where course_code = ?", (code,))}
    return sum(conf.get(i, 0) for i in ids) / (3 * len(ids)) if ids else None


def _blend(cards: float, topics: float | None, mock: float | None) -> float:
    """Preparation = weighted mix of flashcard mastery (0.35), topic confidence (0.35) and latest mock (0.30); missing parts drop out."""
    parts = [(cards, 0.35), (topics, 0.35), (mock, 0.30)]
    have = [(v, w) for v, w in parts if v is not None]
    return round(sum(v * w for v, w in have) / sum(w for _, w in have), 3)


def topics(c: sqlite3.Connection, code: str) -> dict:
    r = c.execute("select body_md from derived where course_code = ? and kind = 'learn_guide' order by id desc limit 1", (code,)).fetchone()
    guide = json.loads(r["body_md"]) if r else []
    st = {x["topic_id"]: dict(x) for x in c.execute("select * from topic_status where course_code = ?", (code,))}
    out = [{**t, "confidence": st.get(t["id"], {}).get("confidence", 0), "reviews": st.get(t["id"], {}).get("reviews", 0),
            "updated_at": st.get(t["id"], {}).get("updated_at")} for t in guide]
    # Revise next: lowest confidence first, then least recently touched, then guide order
    nxt = sorted(out, key=lambda t: (t["confidence"], t["updated_at"] or "", guide.index(next(g for g in guide if g["id"] == t["id"]))))
    return {"topics": out, "next": [t["id"] for t in nxt if t["confidence"] < 3][:3],
            "coverage": _topic_coverage(c, code), "counts": {k: sum(1 for t in out if t["confidence"] == k) for k in range(4)}}


def set_topic(c: sqlite3.Connection, code: str, topic_id: str, confidence: int) -> None:
    if not 0 <= confidence <= 3:
        raise ValueError("confidence must be 0–3")
    c.execute(
        "insert into topic_status (course_code, topic_id, confidence, reviews) values (?,?,?,1) on conflict(course_code, topic_id) "
        "do update set confidence = excluded.confidence, reviews = reviews + 1, updated_at = datetime('now')",
        (code, topic_id, confidence),
    )


def review(c: sqlite3.Connection, code: str, idx: int, grade: str, now: datetime | None = None) -> dict:
    if grade not in ("again", "good", "easy"):
        raise ValueError("grade must be again, good or easy")
    now = now or datetime.now()
    r = c.execute("select box, reviews, lapses from card_review where course_code = ? and card_idx = ?", (code, idx)).fetchone()
    box, reviews, lapses = (r["box"], r["reviews"], r["lapses"]) if r else (1, 0, 0)
    if grade == "again":
        box, lapses = 1, lapses + 1
    elif grade == "good":
        box = min(5, box + 1)
    else:
        box = min(5, box + 2)
    due = now + timedelta(days=INTERVAL_DAYS[box]) if box > 1 else now + timedelta(minutes=2)
    c.execute(
        "insert into card_review (course_code, card_idx, box, due_at, reviews, lapses, last_grade, updated_at) "
        "values (?,?,?,?,?,?,?,datetime('now')) on conflict(course_code, card_idx) do update set box=excluded.box, "
        "due_at=excluded.due_at, reviews=excluded.reviews, lapses=excluded.lapses, last_grade=excluded.last_grade, "
        "updated_at=excluded.updated_at",
        (code, idx, box, due.isoformat(timespec="seconds"), reviews + 1, lapses, grade),
    )
    return {"box": box, "due_at": due.isoformat(timespec="seconds")}


def sync_prep_level(c: sqlite3.Connection, code: str) -> float:
    lvl = state(c, code)["derivedPrep"]
    c.execute("update prep set prep_level = ?, updated_at = datetime('now') where course_code = ?", (max(0.05, lvl), code))
    return lvl
