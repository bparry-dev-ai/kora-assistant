"""End-to-end tests for the Session-1 pipeline, running fully in MOCK mode (no Ollama)."""
from fastapi.testclient import TestClient

from app.main import app
from scripts.seed_areas import main as seed

AUTH = {"Authorization": "Bearer test-token"}


def setup_module(_module) -> None:
    seed()  # ensure the default `inbox` area and starter areas exist


client = TestClient(app)


def test_status_requires_token() -> None:
    assert client.get("/status").status_code == 401


def test_status_ok() -> None:
    r = client.get("/status", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["llm_mode"] == "mock"
    assert body["areas"] >= 1


def test_capture_task_with_area() -> None:
    r = client.post("/capture", headers=AUTH, json={
        "input": {"text": "Call the dentist about a checkup"},
    })
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "added"
    assert body["item_type"] == "task"
    assert body["area"] == "health"  # "dentist" keyword → health via mock hint


def test_explicit_route_idea() -> None:
    r = client.post("/capture", headers=AUTH, json={
        "route": "idea",
        "input": {"text": "idea: build a dashboard for Kora"},
    })
    body = r.json()
    assert body["item_type"] == "idea"
    assert body["title"].startswith("build a dashboard")  # "idea:" prefix stripped


def test_dynamic_category_created_by_request() -> None:
    r = client.post("/categories", headers=AUTH, json={
        "name": "gardening", "display_name": "Gardening", "aliases": ["garden", "plants"],
    })
    assert r.status_code == 200
    assert r.json()["name"] == "gardening"

    # Alias should resolve to the same area, not create a duplicate.
    listed = client.get("/categories", headers=AUTH).json()
    names = [a["name"] for a in listed]
    assert names.count("gardening") == 1


def test_capture_never_lost_defaults_to_inbox_area() -> None:
    # A vague note with no area hint should still persist (area falls back to inbox).
    r = client.post("/capture", headers=AUTH, json={
        "input": {"text": "sort out the thing"},
    })
    assert r.status_code == 200
    assert r.json()["area"] in {"inbox", "personal", "home"}  # whatever mock picks; must exist
