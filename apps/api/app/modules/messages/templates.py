"""Deterministic message templates (no AI), plain professional English.

Rules (PRODUCT_SPEC §8.2, docs/research/AI_MATCHING_CV.md §4):

* Only confirmed profile facts, the job, the company *name* and a detail the
  user verified themselves are used. Nothing else about the company or the
  recipient is ever stated: a ``[placeholder]`` marks what the user must add.
* "I've attached my CV" appears only when a CV version is attached.
* No flattery, jargon or invented relationships; one ask per message.
* Length rules per channel are checked; content is never padded to reach a
  minimum (a warning says what is missing instead).
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

TEMPLATE_VERSION = "msg-templates.v1"
Channel = Literal[
    "email", "linkedin_invite", "linkedin_message", "cover_letter", "follow_up"
]

INVITE_DEFAULT_MAX = 200
INVITE_HARD_MAX = 300
EMAIL_WORDS = (80, 130)
COVER_WORDS = (180, 250)
LINKEDIN_MESSAGE_CHARS = (400, 600)
SUBJECT_SOFT_MAX = 60

ATTACH_RE = re.compile(
    r"\b(attached|attaching|attach|enclosed|enclosing|adjunto|adjunta|adjunt)\b", re.I
)
URL_RE = re.compile(r"https?://|www\.", re.I)
PLACEHOLDER_RE = re.compile(r"\[[^\[\]\n]{1,80}\]")


@dataclass
class MessageContext:
    sender_name: str | None = None
    headline: str | None = None
    current_title: str | None = None
    current_company: str | None = None
    skills: list[str] = field(default_factory=list)
    matched_skills: list[str] = field(default_factory=list)
    degree: str | None = None
    field_of_study: str | None = None
    institution: str | None = None
    project_names: list[str] = field(default_factory=list)
    experience: list[tuple[str, str, list[str]]] = field(default_factory=list)
    company_name: str | None = None
    verified_detail: str | None = None
    job_title: str | None = None
    recipient_name: str | None = None
    attached_cv: bool = False
    sent_on: date | None = None
    invite_max_chars: int = INVITE_DEFAULT_MAX


@dataclass
class Check:
    rule: str
    ok: bool
    detail: str


@dataclass
class Draft:
    subject: str | None
    body: str
    placeholders: list[str]
    missing_info: list[str]
    checks: list[Check]
    warnings: list[str]


def _and(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def words(text: str) -> int:
    return len(re.findall(r"\b[\w'’-]+\b", text))


def _first_name(full: str | None) -> str | None:
    if not full:
        return None
    first = full.strip().split()[0]
    return first if first and not PLACEHOLDER_RE.fullmatch(first) else None


def _company(ctx: MessageContext, missing: list[str]) -> str:
    if ctx.company_name:
        return ctx.company_name
    missing.append("company")
    return "[Company]"


def _detail(ctx: MessageContext, company: str, missing: list[str]) -> str:
    if ctx.verified_detail:
        return ctx.verified_detail.strip().rstrip(".")
    missing.append("verified company detail")
    return f"[specific thing you liked about {company}]"


def _name(ctx: MessageContext, missing: list[str]) -> str:
    if ctx.sender_name:
        return ctx.sender_name
    missing.append("your name (set a display name)")
    return "[Your name]"


def _intro(ctx: MessageContext, missing: list[str]) -> str:
    if ctx.current_title and ctx.current_company:
        return f"currently working as {_article(ctx.current_title)} at {ctx.current_company}"
    if ctx.headline:
        return _article(ctx.headline)
    if ctx.current_title:
        return f"currently working as {_article(ctx.current_title)}"
    missing.append("headline or current role")
    return "[a short description of your current role]"


def _article(phrase: str) -> str:
    stripped = phrase.strip()
    lowered = stripped.lower()
    if lowered.startswith(("a ", "an ", "the ")):
        return stripped
    return ("an " if lowered[:1] in "aeiou" else "a ") + stripped


def _skills_sentence(ctx: MessageContext) -> str | None:
    if not ctx.skills:
        return None
    return f"I work mainly with {_and(ctx.skills[:3])}."


def _match_sentence(ctx: MessageContext) -> str | None:
    if not ctx.matched_skills or not ctx.job_title:
        return None
    return f"The role mentions {_and(ctx.matched_skills[:3])}, which are part of my experience."


def _education_sentence(ctx: MessageContext) -> str | None:
    if ctx.degree and ctx.field_of_study:
        return f"I hold {_article(ctx.degree)} in {ctx.field_of_study}."
    if ctx.degree:
        return f"I hold {_article(ctx.degree)}."
    return None


def _projects_sentence(ctx: MessageContext) -> str | None:
    if len(ctx.project_names) >= 2:
        return "I've also built several personal projects."
    if len(ctx.project_names) == 1:
        return f"I've also built a personal project, {ctx.project_names[0]}."
    return None


def _greeting(ctx: MessageContext, formal: bool = False) -> str:
    first = _first_name(ctx.recipient_name)
    if formal:
        return (
            f"Dear {ctx.recipient_name},"
            if ctx.recipient_name
            else "Dear Hiring Manager,"
        )
    return f"Hi {first}," if first else "Hello,"


def _finish(
    subject: str | None,
    body: str,
    missing: list[str],
    checks: list[Check],
    warnings: list[str],
    ctx: MessageContext,
) -> Draft:
    checks.append(attached_check(body, ctx.attached_cv))
    placeholders = sorted(set(PLACEHOLDER_RE.findall(body + "\n" + (subject or ""))))
    checks.append(
        Check(
            "placeholders_resolved",
            not placeholders,
            "Replace the [bracketed] placeholders before sending."
            if placeholders
            else "No placeholders left.",
        )
    )
    return Draft(subject, body, placeholders, sorted(set(missing)), checks, warnings)


def attached_check(body: str, attached: bool) -> Check:
    mentions = bool(ATTACH_RE.search(body))
    if mentions and not attached:
        return Check(
            "attached_cv",
            False,
            "The text mentions an attachment but no CV version is attached.",
        )
    return Check("attached_cv", True, "Attachment mention matches the attached CV.")


def _fit(
    core: list[str | None], optional: list[str | None], limit: int, count: object
) -> list[str]:
    """Core sentences plus as many optional ones (in priority order) as fit."""
    assert callable(count)
    chosen = [s for s in core if s]
    for sentence in optional:
        if sentence and count(" ".join([*chosen, sentence])) <= limit:
            chosen.append(sentence)
    return chosen


def email(ctx: MessageContext) -> Draft:
    missing: list[str] = []
    warnings: list[str] = []
    name = _name(ctx, missing)
    company = _company(ctx, missing)
    intro = f"I'm {name}, {_intro(ctx, missing)}."
    if ctx.job_title:
        interest = f"I'm writing about the {ctx.job_title} position at {company}."
        detail = (
            f"I also found {_detail(ctx, company, missing)} particularly interesting."
        )
        ask = (
            "I'd welcome the chance to talk about how I could contribute to your team."
        )
        subject = f"{ctx.job_title} application – {name}"
    else:
        interest = (
            f"I came across {company} and found {_detail(ctx, company, missing)} "
            "particularly interesting."
        )
        detail = None
        ask = "I'd love to explore whether there might be an opportunity to join your team."
        role = ctx.headline or ctx.current_title
        subject = f"{role} – {name}" if role else f"Introduction – {name}"
    attached = "I've attached my CV." if ctx.attached_cv else None
    greeting = _greeting(ctx)
    sign = f"Best,\n{name}"
    fixed = words(" ".join([greeting, intro, interest, ask, attached or "", sign]))
    budget = EMAIL_WORDS[1] - fixed
    extras = _fit(
        [],
        [
            _skills_sentence(ctx),
            _match_sentence(ctx),
            detail,
            _projects_sentence(ctx),
            _education_sentence(ctx),
        ],
        budget,
        words,
    )
    first_para = " ".join(
        [
            intro,
            *[
                s
                for s in extras
                if s
                in (
                    _skills_sentence(ctx),
                    _education_sentence(ctx),
                    _projects_sentence(ctx),
                )
            ],
        ]
    )
    second_para = " ".join(
        [interest, *[s for s in extras if s in (_match_sentence(ctx), detail)], ask]
    )
    paragraphs = [greeting, first_para, second_para]
    if attached:
        paragraphs.append(attached)
    paragraphs.append(sign)
    body = "\n\n".join(paragraphs)
    checks = [email_length_check(body), subject_check(subject)]
    if not checks[0].ok and words(body) < EMAIL_WORDS[0]:
        warnings.append(
            "The email is shorter than 80 words because your profile has few "
            "confirmed facts; add details yourself rather than generic filler."
        )
    return _finish(subject, body, missing, checks, warnings, ctx)


def email_length_check(body: str) -> Check:
    n = words(body)
    lo, hi = EMAIL_WORDS
    return Check("email_body_words", lo <= n <= hi, f"{n} words (target {lo}–{hi}).")


def subject_check(subject: str | None) -> Check:
    n = len(subject or "")
    return Check(
        "subject_length",
        0 < n <= SUBJECT_SOFT_MAX,
        f"{n} characters (aim for at most {SUBJECT_SOFT_MAX}).",
    )


def invite_check(body: str, max_chars: int) -> Check:
    n = len(body)
    return Check("invite_chars", n <= max_chars, f"{n} characters (limit {max_chars}).")


def linkedin_invite(ctx: MessageContext) -> Draft:
    missing: list[str] = []
    name = _name(ctx, missing)
    company = _company(ctx, missing)
    first = _first_name(ctx.recipient_name)
    hi = f"Hi {first}," if first else "Hi,"
    role = ctx.current_title or ctx.headline
    skills = ctx.matched_skills[:2] or ctx.skills[:2]
    who_long = (
        f"I'm {name}, {_article(role)} working with {_and(skills)}."
        if role and skills
        else None
    )
    who_mid = f"I'm {name}, {_article(role)}." if role else None
    who_short = f"I'm {name}."
    interest_long = (
        f"I saw the {ctx.job_title} role at {company}."
        if ctx.job_title
        else f"I'm interested in opportunities at {company}."
    )
    interest_short = f"I'm interested in {company}."
    close = "I'd be glad to connect."
    limit = ctx.invite_max_chars
    body = None
    for who in (who_long, who_mid, who_short):
        for interest in (interest_long, interest_short):
            if who is None:
                continue
            candidate = " ".join([hi, who, interest, close])
            if len(candidate) <= limit:
                body = candidate
                break
        if body:
            break
    warnings: list[str] = []
    if body is None:
        body = " ".join([hi, who_short, interest_short])
        if len(body) > limit:
            body = body[:limit].rsplit(" ", 1)[0]
            warnings.append("Shortened to fit the character limit; review the ending.")
    checks = [
        invite_check(body, limit),
        Check("no_links", not URL_RE.search(body), "Invites should not contain links."),
    ]
    return _finish(None, body, missing, checks, warnings, ctx)


def linkedin_message(ctx: MessageContext) -> Draft:
    missing: list[str] = []
    name = _name(ctx, missing)
    company = _company(ctx, missing)
    intro = f"I'm {name}, {_intro(ctx, missing)}."
    if ctx.job_title:
        interest = f"I noticed the {ctx.job_title} role at {company}."
        ask = "Would you be open to a short conversation about it?"
    else:
        interest = (
            f"I came across {company} and found {_detail(ctx, company, missing)} "
            "particularly interesting."
        )
        ask = "Would you be open to a short conversation about possible opportunities?"
    attached = "I've attached my CV." if ctx.attached_cv else None
    greeting = _greeting(ctx)
    sign = f"Best,\n{name}"
    core_len = len(" ".join([greeting, intro, interest, ask, attached or "", sign]))
    extras = _fit(
        [],
        [_skills_sentence(ctx), _match_sentence(ctx), _projects_sentence(ctx)],
        LINKEDIN_MESSAGE_CHARS[1] - core_len,
        len,
    )
    body = "\n\n".join(
        [greeting, " ".join([intro, *extras]), " ".join([interest, ask])]
        + ([attached] if attached else [])
        + [sign]
    )
    lo, hi = LINKEDIN_MESSAGE_CHARS
    checks = [
        Check(
            "message_chars", len(body) <= hi, f"{len(body)} characters (aim {lo}–{hi})."
        )
    ]
    return _finish(None, body, missing, checks, [], ctx)


def cover_letter(ctx: MessageContext) -> Draft:
    missing: list[str] = []
    warnings: list[str] = []
    name = _name(ctx, missing)
    company = _company(ctx, missing)
    opening = (
        f"I'm applying for the {ctx.job_title} position at {company}."
        if ctx.job_title
        else f"I'm writing to express my interest in joining {company}."
    )
    paragraphs: list[str] = [_greeting(ctx, formal=True), opening]
    lo, hi = COVER_WORDS
    closing = "I'd welcome the opportunity to discuss how I could contribute. Thank you for your time."
    if ctx.attached_cv:
        closing += " I've attached my CV for your reference."
    sign = f"Best regards,\n{name}"

    def total(extra: list[str]) -> int:
        return words("\n\n".join(paragraphs + extra + [closing, sign]))

    body_parts: list[str] = []
    for title, employer, highlights in ctx.experience[:2]:
        block = f"In my role as {title} at {employer}, my work included:"
        lines = [f"- {h}" for h in highlights[:3]]
        candidate = (
            "\n".join([block, *lines]) if lines else f"I work as {title} at {employer}."
        )
        if total([*body_parts, candidate]) <= hi:
            body_parts.append(candidate)
    for sentence in (
        f"My main skills include {_and(ctx.skills[:5])}." if ctx.skills else None,
        _match_sentence(ctx),
        (
            f"I hold {_article(ctx.degree)}"
            + (f" in {ctx.field_of_study}" if ctx.field_of_study else "")
            + (f" from {ctx.institution}" if ctx.institution else "")
            + "."
        )
        if ctx.degree
        else None,
        f"I'm interested in {company} because of {_detail(ctx, company, missing)}.",
    ):
        if sentence and total([*body_parts, sentence]) <= hi:
            body_parts.append(sentence)
    body = "\n\n".join(paragraphs + body_parts + [closing, sign])
    n = words(body)
    checks = [
        Check("cover_letter_words", lo <= n <= hi, f"{n} words (target {lo}–{hi}).")
    ]
    if n < lo:
        warnings.append(
            "The letter is shorter than 180 words because few confirmed facts are "
            "available; add your own details rather than filler."
        )
    return _finish(None, body, missing, checks, warnings, ctx)


def follow_up(ctx: MessageContext) -> Draft:
    missing: list[str] = []
    name = _name(ctx, missing)
    company = _company(ctx, missing)
    if ctx.sent_on:
        when = f"{ctx.sent_on.day} {ctx.sent_on.strftime('%B %Y')}"
    else:
        missing.append("date of the first message")
        when = "[date you sent it]"
    what = (
        f"my application for the {ctx.job_title} position at {company}"
        if ctx.job_title
        else f"my message about opportunities at {company}"
    )
    sentences = [
        f"I'm following up on {what}, sent on {when}.",
        "I'm still interested and happy to share more details if useful.",
        "Is there any update you can share?",
    ]
    if ctx.attached_cv:
        sentences.insert(2, "I've attached my CV again for convenience.")
    body = "\n\n".join([_greeting(ctx), " ".join(sentences), f"Best,\n{name}"])
    subject = (
        f"Following up: {ctx.job_title} application – {name}"
        if ctx.job_title
        else f"Following up – {name}"
    )
    checks = [
        Check(
            "follow_up_sentences",
            2 <= len(sentences) <= 4,
            f"{len(sentences)} sentences (target 2–4).",
        )
    ]
    return _finish(subject, body, missing, checks, [], ctx)


GENERATORS = {
    "email": email,
    "linkedin_invite": linkedin_invite,
    "linkedin_message": linkedin_message,
    "cover_letter": cover_letter,
    "follow_up": follow_up,
}


def recheck(
    channel: str, subject: str | None, body: str, attached: bool, max_chars: int
) -> list[Check]:
    """Checks for a user-edited draft."""
    checks: list[Check] = []
    if channel == "email":
        checks += [email_length_check(body), subject_check(subject)]
    elif channel == "linkedin_invite":
        checks += [
            invite_check(body, max_chars),
            Check(
                "no_links", not URL_RE.search(body), "Invites should not contain links."
            ),
        ]
    elif channel == "cover_letter":
        n = words(body)
        checks.append(
            Check(
                "cover_letter_words",
                COVER_WORDS[0] <= n <= COVER_WORDS[1],
                f"{n} words.",
            )
        )
    checks.append(attached_check(body, attached))
    placeholders = PLACEHOLDER_RE.findall(body + "\n" + (subject or ""))
    checks.append(
        Check(
            "placeholders_resolved",
            not placeholders,
            "Replace the [bracketed] placeholders before sending."
            if placeholders
            else "No placeholders left.",
        )
    )
    return checks
