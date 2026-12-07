"""Specification scenario "unauthorised approval".

There is no approval stage (D-058): completing a reconciliation is the final step. These tests prove
that the completion, reopen, adjustment and journal endpoints are each guarded by their own
permission, by giving a user a reduced role that lacks them (the documented way to add narrower
roles later, with no endpoint changes).
"""

from sqlalchemy import select

from app.platform.models import Role, UserOrganisation
from tests.test_ai_assistance import complete_october
from tests.test_reconciliation_api import BASE

VIEW_ONLY = ("bank_reconciliation.view", "bank_reconciliation.report.view", "bank_reconciliation.accounts.view",
             "audit.view")


def _reduced_role(db, code, keep):
    member = db.scalars(select(Role).where(Role.code == "member")).one()
    role = Role(code=code, name="Reviewer (test)", is_system=False,
                permissions=[p for p in member.permissions if p.code in keep])
    db.add(role)
    db.flush()
    return role


def test_unauthorised_completion_and_approval_like_actions_are_refused(client, october, db, login):
    s = october
    role = _reduced_role(db, "test_viewer", VIEW_ONLY)
    viewer = s["users"]["member2"]
    m = db.scalars(select(UserOrganisation).where(UserOrganisation.user_id == viewer.id)).one()
    m.role_id = role.id
    db.commit()
    hv = login(viewer, s["org"])
    base = f"{BASE}/reconciliations/{s['rec']['id']}"
    assert client.get(f"{base}/calculation", headers=hv).status_code == 200          # may look
    for method, path, body in (("post", f"{base}/complete", {"note": "x"}),
                               ("post", f"{base}/reopen", {"reason": "x" * 5}),
                               ("post", f"{base}/adjustments/accept", {"all_proposed": True}),
                               ("post", f"{base}/runs", None),
                               ("post", f"{base}/reports", {"kind": "reconciliation_workbook"})):
        r = getattr(client, method)(path, headers=hv, json=body)
        assert r.status_code == 403, (path, r.status_code, r.text)

    complete_october(client, s)                                                       # a member may
    r = client.post(f"{base}/reopen", headers=hv, json={"reason": "Viewer tries to reopen"})
    assert r.status_code == 403
    rec = client.get(base, headers=s["h"]).json()
    assert rec["status"] == "completed"
    log = client.get("/api/v1/audit-logs", headers=s["h"], params={"entity_id": s["rec"]["id"]}).json()
    assert [e["action"] for e in log].count("reconciliation.completed") == 1
