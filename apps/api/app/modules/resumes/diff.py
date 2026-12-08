"""Item-level diff between two résumé versions (by stable fact id)."""

import difflib
from typing import Any, Literal

from pydantic import BaseModel

from app.modules.resumes.cv_schema import SECTIONS, ResumeContent

Change = Literal["added", "removed", "moved", "hidden", "shown", "modified"]


class TextToken(BaseModel):
    t: Literal["equal", "del", "ins"]
    text: str


class FieldChange(BaseModel):
    field: str
    before: Any
    after: Any
    tokens: list[TextToken] | None = None


class HighlightDiff(BaseModel):
    id: str
    changes: list[Change]
    position_before: int | None
    position_after: int | None
    before: str | None
    after: str | None
    tokens: list[TextToken] | None = None


class ItemDiff(BaseModel):
    item_id: str
    label: str
    changes: list[Change]
    position_before: int | None
    position_after: int | None
    fields: list[FieldChange] = []
    highlights: list[HighlightDiff] = []


class SectionDiff(BaseModel):
    section: str
    items: list[ItemDiff]


class ContentDiff(BaseModel):
    basics: list[FieldChange]
    sections: list[SectionDiff]
    changed_items: int


def word_tokens(before: str, after: str) -> list[TextToken]:
    a, b = before.split(), after.split()
    out: list[TextToken] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b).get_opcodes():
        if op == "equal":
            out.append(TextToken(t="equal", text=" ".join(a[i1:i2])))
        else:
            if i2 > i1:
                out.append(TextToken(t="del", text=" ".join(a[i1:i2])))
            if j2 > j1:
                out.append(TextToken(t="ins", text=" ".join(b[j1:j2])))
    return out


def _label(item: Any) -> str:
    for attr in ("position", "name", "study_type", "institution", "language"):
        value = getattr(item, attr, None)
        if value:
            return str(value)
    return str(item.id)


def _moved(ids_before: list[str], ids_after: list[str]) -> set[str]:
    """Ids whose relative order among common ids changed."""
    common = [i for i in ids_before if i in set(ids_after)]
    after_common = [i for i in ids_after if i in set(ids_before)]
    return {fid for pos, fid in enumerate(common) if after_common.index(fid) != pos}


def _field_changes(a: Any, b: Any, skip: set[str]) -> list[FieldChange]:
    da = a.model_dump(mode="json", exclude=skip)
    db = b.model_dump(mode="json", exclude=skip)
    out = []
    for key in sorted(set(da) | set(db)):
        if da.get(key) != db.get(key):
            before, after = da.get(key), db.get(key)
            tokens = (
                word_tokens(before, after)
                if isinstance(before, str) and isinstance(after, str)
                else None
            )
            out.append(
                FieldChange(field=key, before=before, after=after, tokens=tokens)
            )
    return out


def _highlight_diffs(a: Any | None, b: Any | None) -> list[HighlightDiff]:
    ha = list(getattr(a, "highlights", []) or [])
    hb = list(getattr(b, "highlights", []) or [])
    ia = {h.id: (i, h) for i, h in enumerate(ha)}
    ib = {h.id: (i, h) for i, h in enumerate(hb)}
    moved = _moved([h.id for h in ha], [h.id for h in hb])
    out: list[HighlightDiff] = []
    for hid in [h.id for h in hb] + [h.id for h in ha if h.id not in ib]:
        before = ia.get(hid)
        after = ib.get(hid)
        changes: list[Change] = []
        if before is None:
            changes.append("added")
        elif after is None:
            changes.append("removed")
        else:
            if hid in moved:
                changes.append("moved")
            if before[1].hidden != after[1].hidden:
                changes.append("hidden" if after[1].hidden else "shown")
            if before[1].text != after[1].text:
                changes.append("modified")
        if not changes:
            continue
        out.append(
            HighlightDiff(
                id=hid,
                changes=changes,
                position_before=before[0] if before else None,
                position_after=after[0] if after else None,
                before=before[1].text if before else None,
                after=after[1].text if after else None,
                tokens=word_tokens(before[1].text, after[1].text)
                if before and after and before[1].text != after[1].text
                else None,
            )
        )
    return out


def diff(before: ResumeContent, after: ResumeContent) -> ContentDiff:
    basics = _field_changes(before.basics, after.basics, set())
    sections: list[SectionDiff] = []
    changed = 0
    for section in SECTIONS:
        items_a = getattr(before, section)
        items_b = getattr(after, section)
        ia = {it.id: (i, it) for i, it in enumerate(items_a)}
        ib = {it.id: (i, it) for i, it in enumerate(items_b)}
        moved = _moved([it.id for it in items_a], [it.id for it in items_b])
        out: list[ItemDiff] = []
        for fid in [it.id for it in items_b] + [
            it.id for it in items_a if it.id not in ib
        ]:
            a, b = ia.get(fid), ib.get(fid)
            changes: list[Change] = []
            fields: list[FieldChange] = []
            if a is None:
                changes.append("added")
            elif b is None:
                changes.append("removed")
            else:
                if fid in moved:
                    changes.append("moved")
                if a[1].hidden != b[1].hidden:
                    changes.append("hidden" if b[1].hidden else "shown")
                fields = _field_changes(a[1], b[1], {"hidden", "highlights", "id"})
                if fields:
                    changes.append("modified")
            highlights = _highlight_diffs(a[1] if a else None, b[1] if b else None)
            if highlights and not changes:
                changes.append("modified")
            if not changes:
                continue
            changed += 1
            out.append(
                ItemDiff(
                    item_id=fid,
                    label=_label((b or a)[1]),  # type: ignore[index]
                    changes=changes,
                    position_before=a[0] if a else None,
                    position_after=b[0] if b else None,
                    fields=fields,
                    highlights=highlights,
                )
            )
        sections.append(SectionDiff(section=section, items=out))
    return ContentDiff(basics=basics, sections=sections, changed_items=changed)
