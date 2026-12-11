import pytest

from app import create_app, matching
from app.models import Match, User, db
from seed import seed


@pytest.fixture
def client():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "SECRET_KEY": "test", "TESTING": True})
    with app.app_context():
        seed()
        yield app.test_client()
        db.session.remove()


def login(c, email):
    token = c.post("/api/login", json={"email": email, "password": "demo12345"}).json["token"]
    return {"Authorization": f"Bearer {token}"}


def test_compatibility():
    assert matching.compatible("O-", "AB+")
    assert not matching.compatible("B+", "B-")
    assert not matching.compatible("A+", "B+")


def test_request_to_donation(client):
    patient, admin = login(client, "patient@demo.in"), login(client, "admin@demo.in")
    due = client.get("/api/dashboard", headers=patient).json["next_transfusion"]
    r = client.post("/api/requests", headers=patient, json={"units": 1, "needed_by": due, "hospital": "GH"})
    assert r.status_code == 201 and r.json["invited"] > 0
    m = Match.query.filter_by(status="invited").first()
    donor = login(client, db.session.get(User, m.donor_id).email)
    assert client.post(f"/api/matches/{m.id}/accept", headers=donor).status_code == 200
    assert client.post(f"/api/matches/{m.id}/donated", headers=donor).status_code == 403
    assert client.post(f"/api/matches/{m.id}/donated", headers=admin).status_code == 200
    assert client.get("/api/dashboard", headers=patient).json["requests"][-1]["status"] == "fulfilled"


def test_access_and_validation(client):
    assert client.get("/api/dashboard").status_code == 401
    patient = login(client, "patient@demo.in")
    assert client.post("/api/requests", headers=patient, json={"units": 99}).status_code == 400
    assert client.post("/api/register", data="junk").status_code == 400
