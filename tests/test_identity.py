from uuid import uuid4

from fastapi.testclient import TestClient

from apps.api.main import app
from tests.test_access import login


def test_projects():
    c = login()
    project = "support-" + uuid4().hex
    assert c.post("/v1/projects/demo/projects", json={"name": project}).is_success
    assert project in {p["id"] for p in c.get("/session").json()["projects"]}
    assert c.get("/v1/projects/" + project + "/traces").json() == []
    assert login("viewer").get("/v1/projects/" + project + "/traces").status_code == 404
    assert (
        login("engineer")
        .post("/v1/projects/demo/projects", json={"name": project})
        .status_code
        == 403
    )


def test_managed_mode(monkeypatch):
    c = login()
    monkeypatch.setenv("OIDC_ISSUER", "https://id.example")
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://localhost:5173")
    monkeypatch.setenv("OIDC_CLIENT_ID", "local-test")
    assert c.get("/v1/projects/demo/traces").status_code == 404
    assert c.post("/dev/login/admin").status_code == 404
    assert TestClient(app).get("/auth/callback?code=unused").status_code == 403


def test_oidc_code_flow(monkeypatch):
    from time import time
    from urllib.parse import parse_qs, urlparse

    from joserfc import jwt
    from joserfc.jwk import RSAKey

    from apps.api import identity

    issuer = "https://identity.example"
    site = "https://workspace.example"
    monkeypatch.setenv("OIDC_ISSUER", issuer)
    monkeypatch.setenv("PUBLIC_ORIGIN", site)
    monkeypatch.setenv("OIDC_CLIENT_ID", "test-app")
    client, _, _ = identity.identity()
    key = RSAKey.generate_key()

    async def metadata():
        return {
            "issuer": issuer,
            "authorization_endpoint": issuer + "/authorize",
            "token_endpoint": issuer + "/token",
            "jwks_uri": issuer + "/keys",
            "jwks": {"keys": [key.as_dict(private=False)]},
        }

    monkeypatch.setattr(client, "load_server_metadata", metadata)
    monkeypatch.setattr(identity, "identity", lambda: (client, issuer, site))
    c = TestClient(app, base_url=site, follow_redirects=False)
    response = c.get("/auth/login")
    assert response.status_code == 302
    params = parse_qs(urlparse(response.headers["location"]).query)
    assert params["code_challenge_method"] == ["S256"]

    async def exchange(**kwargs):
        assert kwargs["code_verifier"] and kwargs["code"] == "synthetic"
        claims = {
            "iss": issuer,
            "aud": "test-app",
            "sub": "synthetic",
            "iat": int(time()),
            "exp": int(time()) + 120,
            "nonce": params["nonce"][0],
        }
        return {
            "id_token": jwt.encode({"alg": "RS256"}, claims, key),
            "access_token": "synthetic",
        }

    monkeypatch.setattr(client, "fetch_access_token", exchange)
    callback = "/auth/callback?code=synthetic&state=" + params["state"][0]
    assert c.get(callback).status_code == 303
    assert c.get(callback).status_code == 403
    assert not c.get("/session").json()["projects"]


def test_invite():
    admin = login()
    uid = "team-" + uuid4().hex
    admin.post("/v1/projects/demo/projects", json={"name": uid}).raise_for_status()
    path = "/v1/projects/" + uid
    admin.post(
        path + "/invitations", json={"subject": "dev-reviewer", "role": "reviewer"}
    ).raise_for_status()
    url = "/v1/invitations/" + uid
    assert login("viewer").post(url).status_code == 404
    invited = login("reviewer")
    assert invited.post(url).is_success
    assert invited.post(url).status_code == 404
    assert invited.get(path + "/traces").is_success
    assert invited.post(path + "/keys").status_code == 403


def test_delegated_admin_is_not_owner():
    from tests.test_operations import project

    owner = login()
    path = project(owner)
    target = {"subject": "dev-engineer"}
    owner.post(
        path + "/invitations", json={**target, "role": "engineer"}
    ).raise_for_status()
    member = login("engineer")
    uid = path.split("/")[-1]
    member.post("/v1/invitations/" + uid).raise_for_status()
    owner.post(path + "/members", json={**target, "action": "admin"}).raise_for_status()
    item = next(p for p in member.get("/session").json()["projects"] if p["id"] == uid)
    assert item["role"] == "admin" and not item["owner"]
    assert (
        member.post(
            path + "/projects", json={"name": "project-" + uuid4().hex}
        ).status_code
        == 403
    )
    assert (
        member.post(
            path + "/members", json={"subject": "dev-admin", "action": "remove"}
        ).status_code
        == 403
    )
    assert member.get(path + "/keys").is_success
