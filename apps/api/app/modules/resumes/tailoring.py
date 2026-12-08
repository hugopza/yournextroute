"""Deterministic tailoring: keyword extraction, patch proposal, validation
and application (no AI, no text rewriting).

Patches only reorder, hide or show existing facts. ``rewrite`` exists in the
schema but is created by the user only; every patch passes the validator,
which rejects technologies, numbers and names that are not in the confirmed
facts (the base version's content plus confirmed profile facts). Work items
keep their chronological order; their bullets are reordered by relevance.
"""

import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.resumes.cv_schema import (
    Highlight,
    ResumeContent,
    facts_corpus,
    item_text,
    new_id,
)
from app.modules.resumes.skills import canonicalize, count_skills, find_skills, fold

ENGINE = "rules.v1"
PatchOp = Literal["reorder", "hide", "show", "rewrite"]
PatchSection = Literal[
    "work", "education", "projects", "skills", "languages", "highlights", "basics"
]
PatchStatus = Literal["pending", "accepted", "rejected"]
ITEM_SECTIONS = ("work", "education", "projects", "skills", "languages")
HIGHLIGHT_PARENTS = ("work", "education", "projects")
REWRITE_FIELDS = Literal["text", "summary", "description", "label"]


class PatchValidation(BaseModel):
    ok: bool
    issues: list[str] = []


class Patch(BaseModel):
    id: str
    op: PatchOp
    section: PatchSection
    parent_id: str | None = Field(
        default=None, description="Item owning the highlights (section=highlights)."
    )
    target_id: str | None = None
    order: list[str] | None = None
    field: REWRITE_FIELDS | None = None
    new_text: str | None = None
    before_text: str | None = None
    reason: str
    origin: Literal["system", "user"]
    matched_keywords: list[str] = []
    status: PatchStatus = "pending"
    validation: PatchValidation


class Keyword(BaseModel):
    skill: str
    count: int


@dataclass
class TargetText:
    text: str
    label: str


# ------------------------------------------------------------------ keywords


def extract_keywords(target: TargetText) -> list[Keyword]:
    counts = count_skills(target.text)
    return [
        Keyword(skill=s, count=n)
        for s, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def _relevance(text: str, weights: dict[str, int]) -> tuple[int, list[str]]:
    found = find_skills(text)
    matched = sorted(s for s in found if s in weights)
    return sum(weights[s] for s in matched), matched


def _skill_relevance(
    name: str, weights: dict[str, int], target_folded: str
) -> tuple[int, list[str]]:
    canonical = canonicalize(name)
    if canonical and canonical in weights:
        return weights[canonical], [canonical]
    key = fold(name).strip()
    # Skills outside the alias table: literal mention in the job text.
    if len(key) >= 3 and re.search(
        rf"(?<![\w+#]){re.escape(key)}(?![\w+#])", target_folded
    ):
        return 1, [name]
    return 0, []


def _stable_sort(ids: list[str], scores: dict[str, int]) -> list[str]:
    index = {fid: i for i, fid in enumerate(ids)}
    return sorted(ids, key=lambda fid: (-scores[fid], index[fid]))


def _fmt(names: list[str], limit: int = 5) -> str:
    shown = names[:limit]
    more = len(names) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def propose(
    content: ResumeContent, target: TargetText, corpus: str
) -> tuple[list[Keyword], list[Patch]]:
    keywords = extract_keywords(target)
    weights = {k.skill: k.count for k in keywords}
    patches: list[Patch] = []
    if not weights:
        return keywords, patches
    target_folded = fold(target.text)

    def add(**kwargs: Any) -> None:
        patch = Patch(
            id=new_id("pt"),
            origin="system",
            validation=PatchValidation(ok=True),
            **kwargs,
        )
        patch.validation = validate_patch(content, patch, corpus)
        patches.append(patch)

    # 1. Skills: matching skills first.
    if len(content.skills) > 1:
        scores: dict[str, int] = {}
        matched: list[str] = []
        for s in content.skills:
            score, m = _skill_relevance(s.name, weights, target_folded)
            scores[s.id] = score
            if score:
                matched.append(s.name)
        ids = [s.id for s in content.skills]
        new_order = _stable_sort(ids, scores)
        if new_order != ids:
            add(
                op="reorder",
                section="skills",
                order=new_order,
                reason=f"Puts the skills that {target.label} mentions first: {_fmt(matched)}.",
                matched_keywords=sorted(set(matched)),
            )
        for s in content.skills:
            if s.hidden and scores[s.id]:
                add(
                    op="show",
                    section="skills",
                    target_id=s.id,
                    reason=f"{s.name} is mentioned by {target.label}.",
                    matched_keywords=[s.name],
                )

    # 2. Projects: relevant first; irrelevant ones may be hidden.
    project_scores: dict[str, int] = {}
    project_matches: dict[str, list[str]] = {}
    for p in content.projects:
        project_scores[p.id], project_matches[p.id] = _relevance(
            item_text(p) + " " + " ".join(p.keywords), weights
        )
    if len(content.projects) > 1:
        ids = [p.id for p in content.projects]
        new_order = _stable_sort(ids, project_scores)
        if new_order != ids:
            top = [p.name for p in content.projects if project_scores[p.id]]
            add(
                op="reorder",
                section="projects",
                order=new_order,
                reason=f"Moves the projects closest to {target.label} up: {_fmt(top, 3)}.",
                matched_keywords=sorted(
                    {k for v in project_matches.values() for k in v}
                ),
            )
    relevant_projects = [
        p for p in content.projects if project_scores[p.id] and not p.hidden
    ]
    if len(relevant_projects) >= 2:
        for p in content.projects:
            if not p.hidden and project_scores[p.id] == 0:
                add(
                    op="hide",
                    section="projects",
                    target_id=p.id,
                    reason=(
                        f"'{p.name}' uses none of the technologies {target.label} "
                        "mentions; hiding it keeps the CV focused (reject to keep it)."
                    ),
                )
    for p in content.projects:
        if p.hidden and project_scores[p.id]:
            add(
                op="show",
                section="projects",
                target_id=p.id,
                reason=f"'{p.name}' matches {_fmt(project_matches[p.id])}.",
                matched_keywords=project_matches[p.id],
            )

    # 3. Bullets inside each work item / project: relevant first.
    for section in ("work", "projects"):
        for item in getattr(content, section):
            hls: list[Highlight] = item.highlights
            if len(hls) < 2:
                continue
            scores = {}
            matched_all: set[str] = set()
            for h in hls:
                scores[h.id], m = _relevance(h.text, weights)
                matched_all.update(m)
            ids = [h.id for h in hls]
            new_order = _stable_sort(ids, scores)
            if new_order != ids:
                label = (
                    getattr(item, "name", None)
                    or getattr(item, "position", None)
                    or "item"
                )
                add(
                    op="reorder",
                    section="highlights",
                    parent_id=item.id,
                    order=new_order,
                    reason=(
                        f"In '{label}', bullets mentioning {_fmt(sorted(matched_all))} "
                        "come first."
                    ),
                    matched_keywords=sorted(matched_all),
                )

    # 4. Hidden work bullets that match the job.
    for section in HIGHLIGHT_PARENTS:
        for item in getattr(content, section):
            for h in item.highlights:
                if h.hidden:
                    score, m = _relevance(h.text, weights)
                    if score:
                        add(
                            op="show",
                            section="highlights",
                            parent_id=item.id,
                            target_id=h.id,
                            reason=f"This bullet mentions {_fmt(m)}.",
                            matched_keywords=m,
                        )
    return keywords, patches


# ----------------------------------------------------------------- validator

_NUMBER_RE = re.compile(r"(?<![\w.])[$€£]?\d+(?:[.,]\d+)*(?:\s?%|k|K|M|x)?")
_CAP_WORD_RE = re.compile(r"(?<![\w'’])([A-Z][\w+#.&\-]*[\w+#]|[A-Z])(?![\w'’])")
_COMMON_CAPS = {
    "i", "i'm", "i've", "a", "an", "the", "and", "or", "in", "on", "at", "for",
    "with", "to", "of", "by", "from", "as", "my", "our", "we", "it", "this",
    "built", "led", "developed", "designed", "created", "worked", "managed",
}  # fmt: skip


def _find_item(content: ResumeContent, section: str, item_id: str) -> Any | None:
    for item in getattr(content, section, []):
        if item.id == item_id:
            return item
    return None


def _find_parent(content: ResumeContent, parent_id: str) -> Any | None:
    for section in HIGHLIGHT_PARENTS:
        item = _find_item(content, section, parent_id)
        if item is not None:
            return item
    return None


def text_issues(new_text: str, corpus: str) -> list[str]:
    """Technologies, numbers and names in ``new_text`` that the confirmed
    facts do not contain (synonyms allowed through the alias table)."""
    issues: list[str] = []
    new_tech = sorted(find_skills(new_text) - find_skills(corpus))
    if new_tech:
        issues.append(
            "Introduces technologies that are not in your confirmed facts: "
            + ", ".join(new_tech)
            + "."
        )
    corpus_numbers = {
        re.sub(r"\s", "", m.group(0)) for m in _NUMBER_RE.finditer(corpus)
    }
    new_numbers = sorted(
        {
            re.sub(r"\s", "", m.group(0))
            for m in _NUMBER_RE.finditer(new_text)
            if re.sub(r"\s", "", m.group(0)) not in corpus_numbers
        }
    )
    if new_numbers:
        issues.append(
            "Introduces numbers or metrics that are not in your confirmed facts: "
            + ", ".join(new_numbers)
            + "."
        )
    corpus_folded = fold(corpus)
    tech_folded = {fold(t) for t in find_skills(new_text)}
    unknown: list[str] = []
    for sentence in re.split(r"(?<=[.!?:;])\s+|\n", new_text):
        for i, m in enumerate(_CAP_WORD_RE.finditer(sentence)):
            word = m.group(1)
            key = fold(word)
            at_start = m.start() == len(sentence) - len(sentence.lstrip())
            if (at_start and not word.isupper()) or key in _COMMON_CAPS:
                continue
            if any(key in t or t in key for t in tech_folded):
                continue
            if not re.search(rf"(?<![\w]){re.escape(key)}(?![\w])", corpus_folded):
                unknown.append(word)
    if unknown:
        issues.append(
            "Introduces names that are not in your confirmed facts: "
            + ", ".join(sorted(set(unknown)))
            + "."
        )
    return issues


def validate_patch(
    content: ResumeContent, patch: Patch, corpus: str
) -> PatchValidation:
    issues: list[str] = []
    if patch.op == "reorder":
        if patch.order is None:
            issues.append("A reorder patch needs 'order'.")
        elif patch.section in ITEM_SECTIONS:
            ids = [i.id for i in getattr(content, patch.section)]
            if sorted(patch.order) != sorted(ids) or len(set(patch.order)) != len(ids):
                issues.append("The new order must list exactly the existing items.")
        elif patch.section == "highlights":
            parent = _find_parent(content, patch.parent_id or "")
            if parent is None:
                issues.append("Unknown item for the bullets.")
            else:
                ids = [h.id for h in parent.highlights]
                if sorted(patch.order) != sorted(ids) or len(set(patch.order)) != len(
                    ids
                ):
                    issues.append(
                        "The new order must list exactly the existing bullets."
                    )
        else:
            issues.append(f"Section '{patch.section}' cannot be reordered.")
    elif patch.op in ("hide", "show"):
        if patch.section in ITEM_SECTIONS:
            if _find_item(content, patch.section, patch.target_id or "") is None:
                issues.append("Unknown item.")
        elif patch.section == "highlights":
            parent = _find_parent(content, patch.parent_id or "")
            if parent is None or not any(
                h.id == patch.target_id for h in parent.highlights
            ):
                issues.append("Unknown bullet.")
        else:
            issues.append(f"Section '{patch.section}' cannot be hidden.")
    elif patch.op == "rewrite":
        if patch.origin != "user":
            issues.append("Text rewrites can only be written by you (AI is disabled).")
        if not patch.new_text or not patch.new_text.strip():
            issues.append("The new text is empty.")
        elif _rewrite_target(content, patch) is None:
            issues.append("Unknown text to rewrite.")
        else:
            issues.extend(text_issues(patch.new_text, corpus))
    return PatchValidation(ok=not issues, issues=issues)


def _rewrite_target(content: ResumeContent, patch: Patch) -> tuple[Any, str] | None:
    """(object, attribute) that a rewrite patch changes."""
    if patch.section == "basics":
        if patch.field in ("summary", "label"):
            return content.basics, patch.field
        return None
    if patch.section == "highlights":
        parent = _find_parent(content, patch.parent_id or "")
        if parent is None:
            return None
        for h in parent.highlights:
            if h.id == patch.target_id:
                return h, "text"
        return None
    if patch.section in ("work", "projects"):
        item = _find_item(content, patch.section, patch.target_id or "")
        attr = "summary" if patch.section == "work" else "description"
        if item is not None and patch.field in (None, attr):
            return item, attr
    return None


def before_text(content: ResumeContent, patch: Patch) -> str | None:
    target = _rewrite_target(content, patch)
    if target is None:
        return None
    value = getattr(target[0], target[1])
    return value if isinstance(value, str) else None


# ------------------------------------------------------------------- apply


def apply_patches(content: ResumeContent, patches: list[Patch]) -> ResumeContent:
    """New content with ``patches`` applied in order (input is not mutated)."""
    result = content.model_copy(deep=True)
    for patch in patches:
        if patch.op == "reorder" and patch.order is not None:
            if patch.section in ITEM_SECTIONS:
                items = {i.id: i for i in getattr(result, patch.section)}
                setattr(result, patch.section, [items[i] for i in patch.order])
            else:
                parent = _find_parent(result, patch.parent_id or "")
                assert parent is not None
                hls = {h.id: h for h in parent.highlights}
                parent.highlights = [hls[i] for i in patch.order]
        elif patch.op in ("hide", "show"):
            hidden = patch.op == "hide"
            if patch.section in ITEM_SECTIONS:
                item = _find_item(result, patch.section, patch.target_id or "")
                assert item is not None
                item.hidden = hidden
            else:
                parent = _find_parent(result, patch.parent_id or "")
                assert parent is not None
                for h in parent.highlights:
                    if h.id == patch.target_id:
                        h.hidden = hidden
        elif patch.op == "rewrite" and patch.new_text is not None:
            target = _rewrite_target(result, patch)
            assert target is not None
            setattr(target[0], target[1], patch.new_text.strip())
    return ResumeContent.model_validate(result.model_dump())


def corpus_for(content: ResumeContent, profile_facts: dict[str, Any] | None) -> str:
    """Confirmed facts: the base version plus confirmed profile items."""
    parts = [facts_corpus(content)]
    if profile_facts:
        for key in ("headline", "summary"):
            if isinstance(profile_facts.get(key), str):
                parts.append(profile_facts[key])
        for section in ("experience", "education", "projects", "languages", "skills"):
            for item in profile_facts.get(section) or []:
                if isinstance(item, dict) and item.get("confirmed", True):
                    parts.append(
                        " ".join(
                            str(v)
                            for v in item.values()
                            if isinstance(v, (str, int)) and not isinstance(v, bool)
                        )
                    )
                    for list_key in ("highlights", "skills"):
                        values = item.get(list_key) or []
                        parts.append(" ".join(str(v) for v in values))
    return "\n".join(p for p in parts if p)
