from .conftest import login


def _id(client, headers, email):
    return next(u["id"] for u in client.get("/users", headers=headers).json() if u["email"] == email)


def test_only_admin_manages_users(client, as_ops, as_approver):
    assert client.get("/users", headers=as_ops).status_code == 403
    assert client.patch("/users/1", json={"role": "admin"}, headers=as_approver).status_code == 403
    body = {"name": "X Y", "email": "x@example.com", "role": "admin", "password": "temporary-pass"}
    assert client.post("/users", json=body, headers=as_ops).status_code == 403


def test_admin_creates_user_who_must_change_password(client, as_admin):
    body = {"name": "New Approver", "email": "New@Example.com", "role": "approver", "password": "temporary-pass"}
    created = client.post("/users", json=body, headers=as_admin)
    assert created.status_code == 201
    assert created.json()["email"] == "new@example.com" and created.json()["must_change_password"] is True
    assert client.post("/users", json=body, headers=as_admin).status_code == 409

    r = client.post("/auth/login", json={"email": "new@example.com", "password": "temporary-pass"})
    assert r.json()["user"]["must_change_password"] is True
    temp = {"Authorization": f"Bearer {r.json()['access_token']}"}
    # Until the password is changed, only /auth/me and /auth/change-password work.
    assert client.get("/cases", headers=temp).status_code == 403
    assert client.get("/auth/me", headers=temp).status_code == 200

    bad = client.post(
        "/auth/change-password", json={"current_password": "wrong", "new_password": "my-own-password"}, headers=temp
    )
    assert bad.status_code == 400
    same = client.post(
        "/auth/change-password",
        json={"current_password": "temporary-pass", "new_password": "temporary-pass"},
        headers=temp,
    )
    assert same.status_code == 400
    ok = client.post(
        "/auth/change-password",
        json={"current_password": "temporary-pass", "new_password": "my-own-password"},
        headers=temp,
    )
    assert ok.status_code == 200 and ok.json()["user"]["must_change_password"] is False
    fresh = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    assert client.get("/cases", headers=fresh).status_code == 200
    # The old token is revoked by the password change.
    assert client.get("/auth/me", headers=temp).status_code == 401
    login(client, "new@example.com", "my-own-password")


def test_admin_resets_a_password(client, as_admin):
    ops_token = login(client, "ops@finops.local")
    ops_id = _id(client, as_admin, "ops@finops.local")
    r = client.post(f"/users/{ops_id}/reset-password", json={"password": "a-temporary-one"}, headers=as_admin)
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    assert client.get("/auth/me", headers=ops_token).status_code == 401
    assert client.post("/auth/login", json={"email": "ops@finops.local", "password": "DemoPass123!"}).status_code == 401
    login(client, "ops@finops.local", "a-temporary-one")
    me = _id(client, as_admin, "admin@finops.local")
    assert (
        client.post(f"/users/{me}/reset-password", json={"password": "a-temporary-one"}, headers=as_admin).status_code
        == 400
    )
    assert (
        client.post("/users/9999/reset-password", json={"password": "a-temporary-one"}, headers=as_admin).status_code
        == 404
    )


def test_admin_promotes_registered_user_to_approver(client, as_admin):
    client.post("/auth/register", json={"name": "New Hire", "email": "hire@example.com", "password": "longpassword"})
    uid = _id(client, as_admin, "hire@example.com")
    r = client.patch(f"/users/{uid}", json={"role": "approver"}, headers=as_admin)
    assert r.json()["role"] == "approver"
    headers = login(client, "hire@example.com", "longpassword")
    assert client.get("/auth/me", headers=headers).json()["role"] == "approver"


def test_admin_cannot_lock_themselves_out(client, as_admin):
    me = _id(client, as_admin, "admin@finops.local")
    assert client.patch(f"/users/{me}", json={"role": "operations"}, headers=as_admin).status_code == 400
    assert client.patch(f"/users/{me}", json={"is_active": False}, headers=as_admin).status_code == 400
    assert client.patch(f"/users/{me}", json={"role": "admin"}, headers=as_admin).status_code == 200


def test_admin_can_demote_another_admin_who_then_loses_rights(client, as_admin):
    second = {"name": "Second Admin", "email": "admin2@example.com", "role": "admin", "password": "temporary-pass"}
    client.post("/users", json=second, headers=as_admin)
    r = client.post("/auth/login", json={"email": "admin2@example.com", "password": "temporary-pass"})
    temp = {"Authorization": f"Bearer {r.json()['access_token']}"}
    changed = client.post(
        "/auth/change-password",
        json={"current_password": "temporary-pass", "new_password": "second-admin-pass"},
        headers=temp,
    ).json()
    admin2 = {"Authorization": f"Bearer {changed['access_token']}"}
    first_id = _id(client, as_admin, "admin@finops.local")
    second_id = _id(client, as_admin, "admin2@example.com")
    assert client.get("/users", headers=admin2).status_code == 200
    assert client.patch(f"/users/{second_id}", json={"role": "approver"}, headers=as_admin).status_code == 200
    # The role is read on every request, so the demoted admin loses admin rights at once.
    assert client.patch(f"/users/{first_id}", json={"is_active": False}, headers=admin2).status_code == 403


def test_user_changes_are_audited(client, as_admin, as_compliance, as_ops):
    uid = _id(client, as_admin, "analyst@finops.local")
    client.patch(f"/users/{uid}", json={"role": "approver", "is_active": False}, headers=as_admin)
    events = client.get("/users/audit", headers=as_compliance).json()
    kinds = {(e["event_type"], e["target_email"], e["actor"]) for e in events}
    assert ("role_changed", "analyst@finops.local", "admin@finops.local") in kinds
    assert ("user_deactivated", "analyst@finops.local", "admin@finops.local") in kinds
    assert client.get("/users/audit", headers=as_ops).status_code == 403


def test_user_update_validation(client, as_admin):
    assert client.patch("/users/9999", json={"role": "admin"}, headers=as_admin).status_code == 404
    assert client.patch("/users/1", json={"role": "superuser"}, headers=as_admin).status_code == 422
    short = {"name": "X Y", "email": "x@example.com", "role": "approver", "password": "short"}
    assert client.post("/users", json=short, headers=as_admin).status_code == 422
