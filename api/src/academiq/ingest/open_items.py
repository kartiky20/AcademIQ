"""Load open deliverables (tasks for the planner) from data/records/open_items.json. Usage: uv run python -m academiq.ingest.open_items"""

from __future__ import annotations

import json
from pathlib import Path

from academiq import db

PATH = Path(__file__).resolve().parents[4] / "data" / "records" / "open_items.json"


def load(path: Path = PATH) -> int:
    d = json.loads(path.read_text())
    db.init()
    with db.tx() as c:
        c.execute("delete from task where done = 0")
        for t in d["tasks"]:
            c.execute("insert into task (course_code, title, due_at, hours, weight, source) values (?,?,?,?,?,?)",
                      (t["course"], t["title"], t["due"], t["hours"], t["weight"], t["source"]))
        c.execute("insert into setting (key, value) values ('open_items', ?) on conflict(key) do update set value = excluded.value",
                  (json.dumps(d["open"]),))
        db.audit(c, "system", "open_items.load", f"{len(d['tasks'])} tasks, {len(d['open'])} open items")
    return len(d["tasks"])


if __name__ == "__main__":
    print(load())
