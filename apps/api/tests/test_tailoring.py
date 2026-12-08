"""Deterministic tailoring: skill aliases, validator, ordering and the
suggest -> accept/reject -> materialise flow."""

from typing import Any

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from app.modules.resumes import tailoring
from app.modules.resumes.cv_schema import (
    Basics,
    Highlight,
    ProjectItem,
    ResumeContent,
    SkillItem,
    WorkItem,
)
from app.modules.resumes.skills import canonicalize, find_skills
from tests.app_helpers import seed_company, seed_job
from tests.cv_helpers import (
    JOB_DESCRIPTION,
    import_and_confirm,
    set_job_description,
    user_client,
)


def test_skill_aliases_and_boundaries() -> None:
    assert find_skills("JS and React.js on Postgres with k8s") == {
        "JavaScript",
        "React",
        "PostgreSQL",
        "Kubernetes",
    }
    assert canonicalize("ReactJS") == "React"
    assert canonicalize("postgres") == "PostgreSQL"
    assert canonicalize("Node") == "Node.js"
    assert find_skills("JavaScript") == {"JavaScript"}  # not Java
    assert find_skills("C++ and C#") == {"C++", "C#"}
    assert find_skills("go to market, rest of the team") == set()
    assert find_skills("Built REST APIs in Go") == {"REST", "Go"}


def _content() -> ResumeContent:
    return ResumeContent(
        basics=Basics(name="Alex Example", summary="Developer since 2019."),
        work=[
            WorkItem(
                id="w_aaaa1111",
                name="Fictional Labs",
                position="Developer",
                highlights=[
                    Highlight(id="h_aaaa0001", text="Wrote documentation for 3 teams."),
                    Highlight(
                        id="h_aaaa0002", text="Built APIs with FastAPI and Postgres."
                    ),
                ],
            )
        ],
        projects=[
            ProjectItem(
                id="p_aaaa0001", name="Knitting log", description="A notebook."
            ),
            ProjectItem(
                id="p_aaaa0002", name="Route Planner", description="Python tool."
            ),
            ProjectItem(
                id="p_aaaa0003", name="Shop", description="React shop with Docker."
            ),
        ],
        skills=[
            SkillItem(id="s_aaaa0001", name="Photoshop"),
            SkillItem(id="s_aaaa0002", name="Docker"),
            SkillItem(id="s_aaaa0003", name="Python"),
            SkillItem(id="s_aaaa0004", name="PostgreSQL"),
        ],
    )


def test_propose_reorders_by_relevance_and_hides_unrelated() -> None:
    content = _content()
    target = tailoring.TargetText(JOB_DESCRIPTION, "the job")
    corpus = tailoring.corpus_for(content, None)
    keywords, patches = tailoring.propose(content, target, corpus)
    assert {k.skill for k in keywords} >= {"Python", "FastAPI", "PostgreSQL", "Docker"}
    by = {(p.op, p.section): p for p in patches}
    skills = by[("reorder", "skills")]
    assert skills.order == ["s_aaaa0002", "s_aaaa0003", "s_aaaa0004", "s_aaaa0001"]
    assert "Docker" in skills.reason
    projects = by[("reorder", "projects")]
    assert projects.order and projects.order[-1] == "p_aaaa0001"
    hide = by[("hide", "projects")]
    assert hide.target_id == "p_aaaa0001"
    bullets = by[("reorder", "highlights")]
    assert bullets.parent_id == "w_aaaa1111"
    assert bullets.order == ["h_aaaa0002", "h_aaaa0001"]
    assert all(p.validation.ok and p.origin == "system" for p in patches)
    assert not any(p.op == "rewrite" for p in patches)  # never without AI
    # Applying never invents or drops facts.
    result = tailoring.apply_patches(content, patches)
    assert sorted(s.id for s in result.skills) == sorted(s.id for s in content.skills)
    assert [p.hidden for p in result.projects if p.id == "p_aaaa0001"] == [True]


def test_validator_rejects_invented_technology_numbers_and_names() -> None:
    content = _content()
    corpus = tailoring.corpus_for(
        content,
        {
            "skills": [
                {"name": "Redis", "confirmed": True},
                {"name": "Go", "confirmed": False},
            ]
        },
    )

    def rewrite(text: str) -> tailoring.PatchValidation:
        patch = tailoring.Patch(
            id="pt_test0001",
            op="rewrite",
            section="highlights",
            parent_id="w_aaaa1111",
            target_id="h_aaaa0002",
            new_text=text,
            reason="test",
            origin="user",
            validation=tailoring.PatchValidation(ok=True),
        )
        return tailoring.validate_patch(content, patch, corpus)

    assert rewrite("Built APIs with FastAPI and PostgreSQL.").ok
    assert rewrite("Built APIs with FastAPI and Postgres for 3 teams.").ok
    assert rewrite("Cached APIs with Redis.").ok  # confirmed profile fact
    bad = rewrite("Built APIs with FastAPI and Kubernetes.")
    assert not bad.ok and "Kubernetes" in bad.issues[0]
    assert not rewrite("Rewrote services in Go.").ok  # unconfirmed fact
    bad = rewrite("Built APIs with FastAPI, cutting latency by 40%.")
    assert not bad.ok and any("40%" in i for i in bad.issues)
    bad = rewrite("Built APIs with FastAPI for Globex Corporation.")
    assert not bad.ok and any("Globex" in i for i in bad.issues)
    # System patches can never rewrite text.
    patch = tailoring.Patch(
        id="pt_test0002",
        op="rewrite",
        section="highlights",
        parent_id="w_aaaa1111",
        target_id="h_aaaa0002",
        new_text="Built APIs with FastAPI.",
        reason="x",
        origin="system",
        validation=tailoring.PatchValidation(ok=True),
    )
    assert not tailoring.validate_patch(content, patch, corpus).ok


def test_validator_rejects_reorders_that_drop_or_add_items() -> None:
    content = _content()
    for order in (
        ["s_aaaa0001"],
        ["s_aaaa0001", "s_aaaa0002", "s_aaaa0003", "s_new00000"],
    ):
        patch = tailoring.Patch(
            id="pt_test0003",
            op="reorder",
            section="skills",
            order=order,
            reason="x",
            origin="user",
            validation=tailoring.PatchValidation(ok=True),
        )
        assert not tailoring.validate_patch(content, patch, "").ok


def _setup(app: FastAPI, owner_engine: Engine) -> tuple[Any, dict[str, Any], str]:
    client = user_client(app)
    base = import_and_confirm(client)["version"]
    company = seed_company(owner_engine, "Fictional Rocket Co")
    job = seed_job(owner_engine, company, "Backend Developer")
    set_job_description(owner_engine, job, JOB_DESCRIPTION)
    return client, base, job


def test_tailoring_flow_creates_tailored_version(
    app: FastAPI, owner_engine: Engine
) -> None:
    client, base, job = _setup(app, owner_engine)
    r = client.post(
        "/api/v1/tailorings", json={"base_version_id": base["id"], "job_id": job}
    )
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["ai_used"] is False and t["engine"] == "rules.v1"
    skills = {k["skill"] for k in t["keywords"]}
    assert {"Python", "FastAPI", "PostgreSQL", "Docker", "React"} <= skills
    patches = {p["section"]: p for p in t["patches"] if p["op"] == "reorder"}
    skill_patch = patches["skills"]
    base_skills = {s["id"]: s["name"] for s in base["content"]["skills"]}
    ordered = [base_skills[i] for i in skill_patch["order"]]
    assert ordered[:5] == ["Python", "FastAPI", "React", "Docker", "PostgreSQL"]

    url = f"/api/v1/tailorings/{t['id']}"
    # Materialising with nothing accepted is refused.
    assert client.post(f"{url}/materialise").status_code == 422
    r = client.post(
        f"{url}/patches/{skill_patch['id']}/decision", json={"decision": "accepted"}
    )
    assert r.status_code == 200
    others = [p for p in t["patches"] if p["id"] != skill_patch["id"]]
    for p in others:
        client.post(f"{url}/patches/{p['id']}/decision", json={"decision": "rejected"})
    r = client.post(f"{url}/materialise")
    assert r.status_code == 201, r.text
    tailored = r.json()
    assert tailored["kind"] == "tailored"
    assert tailored["parent_version_id"] == base["id"]
    assert tailored["job_id"] == job
    assert [s["name"] for s in tailored["content"]["skills"]][:2] == [
        "Python",
        "FastAPI",
    ]
    assert len(tailored["change_notes"]["accepted"]) == 1
    assert client.get(url).json()["status"] == "materialised"
    assert client.post(f"{url}/materialise").status_code == 409
    # The base version is unchanged.
    again = client.get(f"/api/v1/resume-versions/{base['id']}").json()
    assert again["content"] == base["content"]

    diff = client.get(f"/api/v1/resume-versions/{tailored['id']}/diff").json()
    skill_section = next(s for s in diff["sections"] if s["section"] == "skills")
    moved = {i["label"] for i in skill_section["items"] if "moved" in i["changes"]}
    assert "FastAPI" in moved and "Python" not in moved
    work_section = next(s for s in diff["sections"] if s["section"] == "work")
    assert work_section["items"] == []


def test_user_rewrite_is_validated_and_only_valid_ones_accepted(
    app: FastAPI, owner_engine: Engine
) -> None:
    client, base, job = _setup(app, owner_engine)
    t = client.post(
        "/api/v1/tailorings", json={"base_version_id": base["id"], "job_id": job}
    ).json()
    url = f"/api/v1/tailorings/{t['id']}"
    work = base["content"]["work"][0]
    bullet = work["highlights"][0]
    invented = client.post(
        f"{url}/patches",
        json={
            "op": "rewrite",
            "section": "highlights",
            "parent_id": work["id"],
            "target_id": bullet["id"],
            "new_text": "Built REST APIs with FastAPI and Kubernetes for 12 teams.",
        },
    )
    assert invented.status_code == 201
    bad = invented.json()["patches"][-1]
    assert bad["validation"]["ok"] is False
    assert any("Kubernetes" in i for i in bad["validation"]["issues"])
    assert any("12" in i for i in bad["validation"]["issues"])
    r = client.post(
        f"{url}/patches/{bad['id']}/decision", json={"decision": "accepted"}
    )
    assert r.status_code == 422

    good = client.post(
        f"{url}/patches",
        json={
            "op": "rewrite",
            "section": "highlights",
            "parent_id": work["id"],
            "target_id": bullet["id"],
            "new_text": "Built PostgreSQL-backed REST APIs with FastAPI for 3 internal teams.",
            "reason": "Mirror the job wording.",
        },
    ).json()["patches"][-1]
    assert good["validation"]["ok"] is True, good["validation"]
    assert good["before_text"] == bullet["text"]
    client.post(f"{url}/patches/{good['id']}/decision", json={"decision": "accepted"})
    tailored = client.post(f"{url}/materialise").json()
    new_text = tailored["content"]["work"][0]["highlights"][0]["text"]
    assert new_text.startswith("Built PostgreSQL-backed REST APIs")
    diff = client.get(f"/api/v1/resume-versions/{tailored['id']}/diff").json()
    work_items = next(s for s in diff["sections"] if s["section"] == "work")["items"]
    hl = work_items[0]["highlights"][0]
    assert hl["changes"] == ["modified"]
    assert any(tok["t"] == "ins" for tok in hl["tokens"])


def test_tailoring_for_company_and_unknown_targets(
    app: FastAPI, owner_engine: Engine
) -> None:
    client, base, _ = _setup(app, owner_engine)
    company = seed_company(owner_engine, "Fictional Data Co")
    r = client.post(
        "/api/v1/tailorings",
        json={"base_version_id": base["id"], "company_id": company},
    )
    assert r.status_code == 201
    assert r.json()["patches"] == []  # no known technologies: nothing proposed
    r = client.post("/api/v1/tailorings", json={"base_version_id": base["id"]})
    assert r.status_code == 422
    r = client.post(
        "/api/v1/tailorings",
        json={
            "base_version_id": base["id"],
            "job_id": "00000000-0000-7000-8000-000000000000",
        },
    )
    assert r.status_code == 404
