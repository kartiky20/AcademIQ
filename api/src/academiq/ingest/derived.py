"""Store AI-generated study content (kept separate from source facts, always labelled with its generator)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from academiq.db import audit, init, tx


def save(course: str, kind: str, title: str, md_path: Path, generated_by: str, cites: list[str]) -> int:
    init()
    body = md_path.read_text()
    with tx() as c:
        c.execute("delete from derived where course_code = ? and kind = ? and title = ?", (course, kind, title))
        did = c.execute(
            "insert into derived (course_code, kind, title, body_md, cites, generated_by) values (?,?,?,?,?,?)",
            (course, kind, title, body, json.dumps(cites), generated_by),
        ).lastrowid
        audit(c, generated_by, "derived.save", f"{course} {kind}: {title}")
    return did


if __name__ == "__main__":
    course, kind, title, path, gen = sys.argv[1:6]
    print(save(course, kind, title, Path(path), gen, sys.argv[6:]))
