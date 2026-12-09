"""Financial Analyst: viewing and editing the instructions and skills in the app (D-120)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.agents.financial_analyst import content as c
from app.platform.ai.service import set_provider_override
from tests.analyst_helpers import BASE, ScriptedProvider, good_result, submit

I = f"{BASE}/instructions"
BUDGET = "skills/budget-vs-actual"


@pytest.fixture(autouse=True)
def _no_provider():
    yield
    set_provider_override(None)


def builtin(key: str) -> str:
    return c.builtin_texts()[key]


def save(client, h, key, content, note="Test change", base_version=None, status=200):
    body = {"key": key, "content": content, "note": note}
    if base_version is not None:
        body["base_version"] = base_version
    r = client.put(f"{I}/file", headers=h, json=body)
    assert r.status_code == status, r.text
    return r.json()


def test_list_and_view_for_members(client, fr):
    r = client.get(I, headers=fr["h"]).json()
    assert r["can_edit"] is False and r["problems"] == []
    keys = [f["key"] for f in r["files"]]
    assert keys[0] == "instructions" and len(keys) == 8 and BUDGET in keys
    assert all(f["source"] == "builtin" and f["version"] is None for f in r["files"])
    f = client.get(f"{I}/file", headers=fr["h"], params={"key": BUDGET}).json()
    assert f["content"] == builtin(BUDGET) and f["version"] == 0 and f["source"] == "builtin"
    assert client.get(f"{I}/file", headers=fr["h"], params={"key": "skills/nope"}).status_code == 404
    assert client.get(f"{I}/file", headers=fr["h"], params={"key": "../etc/passwd"}).status_code == 422


def test_members_cannot_edit(client, fr):
    r = client.put(f"{I}/file", headers=fr["h"], json={"key": BUDGET, "content": builtin(BUDGET), "note": "x"})
    assert r.status_code == 403
    assert client.get(I, headers=fr["admin"]).json()["can_edit"] is True


def test_edit_is_versioned_and_used_by_the_next_run(client, fr, db):
    edited = builtin(BUDGET).replace("## Steps", "## House rule\nAlways show variances in KES thousands.\n\n## Steps")
    f = save(client, fr["admin"], BUDGET, edited, "Show variances in thousands", base_version=0)
    assert f["source"] == "organisation" and f["version"] == 1 and "KES thousands" in f["content"]
    listing = {x["key"]: x for x in client.get(I, headers=fr["h"]).json()["files"]}
    assert listing[BUDGET]["source"] == "organisation" and listing[BUDGET]["updated_by"]
    variances = [{"line": "Total income", "actual": 110.0, "budget": 100.0, "variance": 10.0, "variance_pct": 10.0}]
    provider = ScriptedProvider(submit(lambda f: good_result(f, extra={"budget_variances": variances})))
    set_provider_override(provider)
    r = client.post(f"{BASE}/runs", headers=fr["h"], json={"quick_action": "budget"})
    run = r.json()
    assert run["status"] == "completed"
    assert "Always show variances in KES thousands." in provider.calls[0]["system"]
    assert [s["name"] for s in run["skills_used"]] == ["budget-vs-actual"]
    used = run["skills_used"][0]
    assert used["source"] == "organisation" and used["version"] == 1 and used["sha256"] == c._sha(edited)
    assert run["data_used"]["instructions"] == {"source": "builtin", "version": None}
    # The built-in file on disk is unchanged.
    assert "KES thousands" not in builtin(BUDGET)
    # Versions are append-only.
    with pytest.raises(Exception, match="cannot be changed"):
        db.execute(text("UPDATE analyst_content_versions SET note = 'x'"))
        db.commit()
    db.rollback()


def test_invalid_edits_are_refused_and_nothing_breaks(client, fr):
    good = builtin(BUDGET)
    cases = {
        "no header": "Just text",
        "wrong name": good.replace("name: budget-vs-actual", "name: something-else"),
        "unknown quick action": good.replace("quick_action: budget", "quick_action: payroll"),
        "unknown output": good.replace("outputs: [budget_variances", "outputs: [forecast_magic"),
        "missing include": good.replace("order: 20", "includes: [no-such-skill]\norder: 20"),
        "no body": good.split("---\n# Budget")[0] + "---\n",
        "bad order": good.replace("order: 20", "order: soon"),
    }
    for label, content in cases.items():
        chk = client.post(f"{I}/check", headers=fr["admin"], json={"key": BUDGET, "content": content}).json()
        assert chk["ok"] is False and chk["errors"], label
        r = client.put(f"{I}/file", headers=fr["admin"], json={"key": BUDGET, "content": content, "note": "x"})
        assert r.status_code == 422, label
    empty = client.put(f"{I}/file", headers=fr["admin"], json={"key": "instructions", "content": "  ", "note": "x"})
    assert empty.status_code == 422
    nonote = client.put(f"{I}/file", headers=fr["admin"], json={"key": BUDGET, "content": good, "note": " "})
    assert nonote.status_code == 422
    assert all(f["source"] == "builtin" for f in client.get(I, headers=fr["h"]).json()["files"])


def test_check_reports_warnings_and_parsed_header(client, fr):
    content = builtin(BUDGET).replace("quick_action: budget", "quick_action: performance").replace(
        "order: 20", "order: 20\nowner: finance")
    chk = client.post(f"{I}/check", headers=fr["h"], json={"key": BUDGET, "content": content}).json()
    assert chk["ok"] is True and chk["parsed"]["quick_action"] == "performance"
    assert any("also load" in w for w in chk["warnings"]) and any("owner" in w for w in chk["warnings"])
    short = client.post(f"{I}/check", headers=fr["h"], json={"key": "instructions", "content": "Be brief."}).json()
    assert short["ok"] is True and len(short["warnings"]) >= 2


def test_concurrent_edit_is_detected(client, fr):
    save(client, fr["admin"], BUDGET, builtin(BUDGET) + "\nFirst.\n", base_version=0)
    r = client.put(f"{I}/file", headers=fr["admin"],
                   json={"key": BUDGET, "content": builtin(BUDGET) + "\nSecond.\n", "note": "x", "base_version": 0})
    assert r.status_code == 409 and "newer version" in r.json()["detail"]


def test_history_restore_and_reset(client, fr):
    v1 = builtin("instructions") + "\n\n## House style\nUse KES thousands.\n"
    v2 = builtin("instructions") + "\n\n## House style\nUse KES millions.\n"
    save(client, fr["admin"], "instructions", v1, "thousands")
    save(client, fr["admin"], "instructions", v2, "millions")
    hist = client.get(f"{I}/history", headers=fr["h"], params={"key": "instructions"}).json()
    assert [(h["version"], h["action"], h["note"]) for h in hist] == [(2, "edit", "millions"), (1, "edit", "thousands")]
    old = client.get(f"{I}/version", headers=fr["h"], params={"key": "instructions", "version": 1}).json()
    assert "thousands" in old["content"]
    r = client.post(f"{I}/restore", headers=fr["admin"], json={"key": "instructions", "version": 1})
    assert r.status_code == 200 and r.json()["version"] == 3 and "thousands" in r.json()["content"]
    r = client.post(f"{I}/reset", headers=fr["admin"], json={"key": "instructions", "note": "Back to standard"})
    assert r.json()["source"] == "builtin" and r.json()["content"] == builtin("instructions")
    hist = client.get(f"{I}/history", headers=fr["h"], params={"key": "instructions"}).json()
    assert [h["action"] for h in hist] == ["reset", "restore", "edit", "edit"] and hist[0]["uses_builtin"]
    # Restoring the reset version resets again; versions keep counting.
    r = client.post(f"{I}/restore", headers=fr["admin"], json={"key": "instructions", "version": 4})
    assert r.json()["source"] == "builtin" and r.json()["version"] == 5


def test_new_skill_created_selected_and_removed(client, fr):
    r = client.post(f"{I}/skills", headers=fr["admin"], json={"name": "dividend-capacity", "title": "Dividend capacity"})
    assert r.status_code == 201, r.text
    key = "skills/dividend-capacity"
    tpl = r.json()["content"]
    assert "name: dividend-capacity" in tpl
    content = tpl.replace("keywords: [word, another word]", "keywords: [dividend, dividends, rebate]").replace(
        "One line on what this skill does (shown in the app).", "How much dividend the SACCO can afford.")
    save(client, fr["admin"], key, content, "Keywords")
    assert client.post(f"{I}/skills", headers=fr["admin"], json={"name": "dividend-capacity"}).status_code == 409
    assert client.post(f"{I}/skills", headers=fr["admin"], json={"name": "Bad Name!"}).status_code == 422
    pv = client.post(f"{I}/preview", headers=fr["h"], json={"request": "What dividend can we afford this year?"}).json()
    assert "dividend-capacity" in [s["name"] for s in pv["skills"]] and pv["prompt_characters"] > 1000
    provider = ScriptedProvider(submit(good_result))
    set_provider_override(provider)
    run = client.post(f"{BASE}/runs", headers=fr["h"], json={"request": "What dividend can we afford?"}).json()
    assert "dividend-capacity" in [s["name"] for s in run["skills_used"]]
    # A skill another skill includes cannot be removed.
    mgmt = builtin("skills/management-reporting").replace(
        "includes: [financial-performance-analysis, budget-vs-actual, financial-risk-analysis]",
        "includes: [financial-performance-analysis, budget-vs-actual, financial-risk-analysis, dividend-capacity]")
    save(client, fr["admin"], "skills/management-reporting", mgmt, "Include dividends")
    r = client.post(f"{I}/remove", headers=fr["admin"], json={"key": key})
    assert r.status_code == 422 and "include this one" in r.json()["detail"]
    client.post(f"{I}/reset", headers=fr["admin"], json={"key": "skills/management-reporting"})
    assert client.post(f"{I}/remove", headers=fr["admin"], json={"key": key}).json() == {"key": key, "removed": True}
    assert key not in [f["key"] for f in client.get(I, headers=fr["h"]).json()["files"]]
    assert client.post(f"{I}/remove", headers=fr["admin"], json={"key": BUDGET}).status_code == 422  # built-in
    assert client.post(f"{I}/reset", headers=fr["admin"], json={"key": key}).status_code == 422


def test_preview_with_unsaved_draft(client, fr):
    draft = builtin(BUDGET).replace("keywords: [budget,", "keywords: [budget, payroll,")
    pv = client.post(f"{I}/preview", headers=fr["h"], json={"request": "Review payroll costs", "draft_key": BUDGET,
                                                            "draft": draft}).json()
    assert [s["name"] for s in pv["skills"]] == ["budget-vs-actual"]
    pv = client.post(f"{I}/preview", headers=fr["h"], json={"request": "Review payroll costs"}).json()
    assert [s["name"] for s in pv["skills"]] != ["budget-vs-actual"]


def test_stored_edit_that_became_unusable_falls_back_to_builtin(fr, db):
    from app.agents.financial_analyst.instructions import load_for

    # Simulates an edit stored by an older version of the rules: invalid now, so the built-in file is used.
    db.execute(text("INSERT INTO analyst_content_versions (id, organisation_id, key, version, content, sha256, action, "
                    "note, created_at, updated_at) VALUES (gen_random_uuid(), :org, :key, 1, :content, 'x', 'edit', "
                    "'old', now(), now())"),
               {"org": fr["org"].id, "key": BUDGET, "content": "---\nname: Bad Name\n---\nbody"})
    db.commit()
    content = load_for(db, fr["org"].id)
    assert content.sources[BUDGET] == "builtin" and content.problems and "budget-vs-actual" in content.skills


def test_edits_are_per_organisation(client, fr, make_org, login):
    save(client, fr["admin"], BUDGET, builtin(BUDGET) + "\nAlpha only.\n")
    org_b, users_b = make_org("ORG-B", "Beta SACCO")
    hb = login(users_b["administrator"], org_b)
    assert client.get(f"{I}/file", headers=hb, params={"key": BUDGET}).json()["source"] == "builtin"
    assert client.get(f"{I}/history", headers=hb, params={"key": BUDGET}).json() == []
