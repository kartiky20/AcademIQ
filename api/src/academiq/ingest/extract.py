"""Extract text from course materials, preserving slide / page numbers.

Supports .pptx (text + speaker notes + table cells), .pdf (per page), legacy .ppt (binary PowerPoint 97-2003:
text atoms read from the 'PowerPoint Document' stream; slide boundaries recovered from slide containers).
Images inside slides are counted but not OCR'd here; slides that are image-only are flagged so nothing is
silently skipped.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Unit:
    n: int  # slide or page number (1-based)
    text: str
    notes: str = ""
    images: int = 0


@dataclass
class Extracted:
    kind: str
    units: list[Unit] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sha256: str = ""

    @property
    def image_only(self) -> list[int]:
        return [u.n for u in self.units if not u.text.strip() and u.images]


def _pptx(path: Path) -> Extracted:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    out = Extracted("pptx")
    prs = Presentation(str(path))
    for i, slide in enumerate(prs.slides, 1):
        lines, imgs = [], 0

        def walk(shapes):
            nonlocal imgs
            for sh in shapes:
                if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
                    walk(sh.shapes)
                    continue
                if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    imgs += 1
                if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                    for p in sh.text_frame.paragraphs:
                        t = "".join(r.text for r in p.runs).strip()
                        if t:
                            lines.append(("  " * p.level) + t)  # noqa: B023 - walk() runs within this iteration
                if getattr(sh, "has_table", False) and sh.has_table:
                    for row in sh.table.rows:
                        lines.append(" | ".join(c.text.strip() for c in row.cells))  # noqa: B023

        walk(slide.shapes)
        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        out.units.append(Unit(i, "\n".join(lines), notes, imgs))
    return out


def _pdf(path: Path) -> Extracted:
    from pypdf import PdfReader

    out = Extracted("pdf")
    r = PdfReader(str(path))
    for i, page in enumerate(r.pages, 1):
        try:
            t = page.extract_text() or ""
        except Exception as e:  # noqa: BLE001 - malformed page: record, don't drop silently
            t = ""
            out.warnings.append(f"page {i}: {type(e).__name__}")
        imgs = len(getattr(page, "images", []) or [])
        out.units.append(Unit(i, t.strip(), "", imgs))
    return out


SLIDE_CONTAINER, TEXT_CHARS, TEXT_BYTES, NOTES_CONTAINER = 0x03EE, 0x0FA0, 0x0FA8, 0x03F0


def _ppt(path: Path) -> Extracted:
    """Legacy binary PowerPoint: walk the record tree, grouping text atoms by their enclosing slide container."""
    import olefile

    out = Extracted("ppt")
    ole = olefile.OleFileIO(str(path))
    data = ole.openstream("PowerPoint Document").read()
    slides: list[Unit] = []

    def walk(buf: bytes, start: int, end: int, ctx: Unit | None, in_notes: bool) -> None:
        pos = start
        while pos + 8 <= end:
            ver_inst, rtype, rlen = struct.unpack_from("<HHI", buf, pos)
            body = pos + 8
            nxt = body + rlen
            if nxt > end:
                break
            container = (ver_inst & 0x000F) == 0x000F
            if rtype == SLIDE_CONTAINER:
                u = Unit(len(slides) + 1, "")
                slides.append(u)
                walk(buf, body, nxt, u, False)
            elif rtype == NOTES_CONTAINER:
                walk(buf, body, nxt, ctx, True)
            elif container:
                walk(buf, body, nxt, ctx, in_notes)
            elif rtype in (TEXT_CHARS, TEXT_BYTES) and ctx is not None:
                raw = buf[body:nxt]
                t = raw.decode("utf-16-le", "ignore") if rtype == TEXT_CHARS else raw.decode("latin-1", "ignore")
                t = t.replace("\r", "\n").strip()
                if t:
                    if in_notes:
                        ctx.notes += t + "\n"
                    else:
                        ctx.text += t + "\n"
            pos = nxt

    walk(data, 0, len(data), None, False)
    out.units = [Unit(u.n, u.text.strip(), u.notes.strip(), 0) for u in slides]
    if not out.units:
        out.warnings.append("no slide containers found: text could not be located")
    else:
        out.warnings.append("legacy .ppt: slide text and order recovered from the binary format; images not counted")
    return out


def extract(path: Path) -> Extracted:
    suffix = path.suffix.lower()
    fn = {".pptx": _pptx, ".pdf": _pdf, ".ppt": _ppt}.get(suffix)
    if fn is None:
        e = Extracted(suffix.lstrip("."))
        e.warnings.append(f"unsupported file type {suffix}")
        return e
    e = fn(path)
    e.sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    return e


def to_markdown(title: str, e: Extracted) -> str:
    label = "Slide" if e.kind in ("pptx", "ppt") else "Page"
    parts = [f"# {title}", ""]
    for u in e.units:
        parts.append(f"## {label} {u.n}")
        parts.append(u.text or ("_[image-only slide: no extractable text]_" if u.images else "_[no text]_"))
        if u.notes:
            parts.append(f"> Speaker notes: {u.notes}")
        parts.append("")
    if e.warnings:
        parts.append("---\n" + "\n".join(f"- {w}" for w in e.warnings))
    return "\n".join(parts)
