from .conftest import login


def _id(client, headers, email):
    return next(u["id"] for u in client.get("/users", headers=headers).json() if u["email"] == email)


def test_only_admin_manages_users(client, as_ops, as_approver):
    assert client.get("/users", headers=as_ops).status_code == 403
    assert client.patch("/users/1", json={"role": "admin"}, headers=as_approver).status_code == 403


def test_admin_promotes_registered_user_to_approver(client, as_admin):
    client.post("/auth/register", json={"name": "New Hire", "email": "hire@example.com", "password": "longpassword"})
    uid = _id(client, as_admin, "hire@example.com")
    r = client.patch(f"/users/{uid}", json={"role": "approver"}, headers=as_admin)
    assert r.json()["role"] == "approver"
    # The role is read from the database on every request, so the old token gets the new rights.
    headers = login(client, "hire@example.com", "longpassword")
    assert client.get("/auth/me", headers=headers).json()["role"] == "approver"


def test_admin_cannot_lock_themselves_out(client, as_admin):
    me = _id(client, as_admin, "admin@finops.local")
    assert client.patch(f"/users/{me}", json={"role": "operations"}, headers=as_admin).status_code == 400
    assert client.patch(f"/users/{me}", json={"is_active": False}, headers=as_admin).status_code == 400
    assert client.patch(f"/users/{me}", json={"role": "admin"}, headers=as_admin).status_code == 200


def test_user_update_validation(client, as_admin):
    assert client.patch("/users/9999", json={"role": "admin"}, headers=as_admin).status_code == 404
    assert client.patch("/users/1", json={"role": "superuser"}, headers=as_admin).status_code == 422
