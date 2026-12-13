def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/v1/investigations").status_code == 401
    assert client.post("/api/v1/investigations", json={"submitted_claim": "test claim"}).status_code == 401
    assert client.get("/api/v1/system/audit-logs").status_code == 401


def test_register_verify_login_refresh_reset_and_logout(client):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.analyst@thadam.local",
            "username": "newanalyst",
            "full_name": "New Analyst",
            "password": "StrongPassword!123",
        },
    )
    assert reg.status_code == 201, reg.text
    verify_tok = reg.json()["dev_verification_token"]

    ver = client.post("/api/v1/auth/verify-email", json={"token": verify_tok})
    assert ver.status_code == 200
    assert ver.json()["user"]["email_verified"] is True

    login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "newanalyst", "password": "StrongPassword!123"},
    )
    assert login.status_code == 200
    tok_data = login.json()
    headers = {"Authorization": f"Bearer {tok_data['access_token']}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "newanalyst"

    ref = client.post("/api/v1/auth/refresh", json={"refresh_token": tok_data["refresh_token"]})
    assert ref.status_code == 200
    new_refresh = ref.json()["refresh_token"]
    # Old rotated refresh token must fail
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": tok_data["refresh_token"]})
    assert reused.status_code == 401

    # Forgot & reset password
    forgot = client.post("/api/v1/auth/forgot-password", json={"email": "new.analyst@thadam.local"})
    assert forgot.status_code == 200
    reset_tok = forgot.json()["dev_reset_token"]
    reset = client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tok, "new_password": "EvenStrongerPassword!456"},
    )
    assert reset.status_code == 200

    # Refresh token issued prior to password reset must be revoked
    after_reset_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert after_reset_ref.status_code == 401

    login2 = client.post(
        "/api/v1/auth/login",
        json={"identifier": "new.analyst@thadam.local", "password": "EvenStrongerPassword!456"},
    )
    assert login2.status_code == 200
    out = client.post("/api/v1/auth/logout", json={"refresh_token": login2.json()["refresh_token"]})
    assert out.status_code == 200


def test_rbac_enforcement_across_roles(client, admin_headers, investigator_headers, viewer_headers):
    # Viewer cannot create investigations, upload media, or manage users
    r_create = client.post(
        "/api/v1/investigations",
        json={"submitted_claim": "Viewer attempt should be forbidden"},
        headers=viewer_headers,
    )
    assert r_create.status_code == 403

    r_users = client.get("/api/v1/users", headers=investigator_headers)
    assert r_users.status_code == 403

    r_audit = client.get("/api/v1/system/audit-logs", headers=investigator_headers)
    assert r_audit.status_code == 403

    # Admin can view users and verify tamper-evident security audit log chain
    admin_users = client.get("/api/v1/users", headers=admin_headers)
    assert admin_users.status_code == 200
    assert len(admin_users.json()) >= 6

    audit = client.get("/api/v1/system/audit-logs", headers=admin_headers)
    assert audit.status_code == 200
    assert audit.json()["chain_verified"] is True


def test_team_management_and_user_deactivation(client, admin_headers):
    team = client.post(
        "/api/v1/teams",
        json={"name": "Rapid Verification Desk", "description": "Cross-functional triage team"},
        headers=admin_headers,
    )
    assert team.status_code == 201
    team_id = team.json()["id"]

    created = client.post(
        "/api/v1/users",
        json={
            "email": "temp.investigator@thadam.local",
            "username": "tempinv",
            "full_name": "Temp Investigator",
            "password": "TempPassword!789",
            "role": "investigator",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201
    uid_val = created.json()["id"]

    add_m = client.post(
        f"/api/v1/teams/{team_id}/members",
        json={"user_id": uid_val, "role_in_team": "lead"},
        headers=admin_headers,
    )
    assert add_m.status_code == 200

    deact = client.post(f"/api/v1/users/{uid_val}/deactivate", headers=admin_headers)
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    blocked = client.post("/api/v1/auth/login", json={"identifier": "tempinv", "password": "TempPassword!789"})
    assert blocked.status_code == 403
