"""Isolated end-to-end Flask tests for DevTrack.

These tests use a temporary SQLite database and never modify existing students.
Run: python -m pytest -q tests
"""
import os
import re
import sqlite3
from pathlib import Path

import pytest

# A test-only fallback for CI; a real secret is not needed for test data.
os.environ.setdefault("SECRET_KEY", "ci-test-only-do-not-deploy")
import app as application
from progress_features import BANK, REQUIRED

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path, monkeypatch):
    test_database = tmp_path / "devtrack.db"
    monkeypatch.setattr(application, "DATABASE", str(test_database))
    monkeypatch.setattr(application.app, "instance_path", str(tmp_path))
    monkeypatch.delenv("DEVTRACK_DB_PATH", raising=False)
    monkeypatch.setitem(application.app.config, "TESTING", True)
    monkeypatch.setitem(application.app.config, "SESSION_COOKIE_SECURE", False)

    with application.app.app_context():
        application.init_db()
    with sqlite3.connect(test_database) as db:
        for name in ("progress_schema.sql", "lesson_sections_addon.sql"):
            db.executescript((ROOT / "database" / name).read_text(encoding="utf-8"))

    with application.app.test_client() as test_client:
        yield test_client


def token_from_html(response):
    match = re.search(r'name=["\']csrf_token["\']\s+value=["\']([^"\']+)',
                      response.get_data(as_text=True))
    assert match, "Flask CSRF token not found in form"
    return match.group(1)


def register_and_login(client, username="qa_student"):
    register_page = client.get("/register")
    result = client.post("/register", data={
        "username": username,
        "email": f"{username}@example.invalid",
        "password": "QaOnly-Password-1234!",
        "csrf_token": token_from_html(register_page),
    })
    assert result.status_code == 302

    login_page = client.get("/login")
    result = client.post("/login", data={
        "email": f"{username}@example.invalid",
        "password": "QaOnly-Password-1234!",
        "csrf_token": token_from_html(login_page),
    })
    assert result.status_code == 302


def api_csrf(client):
    page = client.get("/student-dashboard")
    assert page.status_code == 200
    match = re.search(r'<meta\s+name=["\']csrf-token["\']\s+content=["\']([^"\']+)',
                      page.get_data(as_text=True))
    assert match, "Missing CSRF meta token in dashboard"
    return {"X-CSRFToken": match.group(1)}


def correct_answers(module):
    return [{"question": q["question"], "answer": q["correct_answer"]}
            for q in BANK[module][:8]]


def test_public_and_protected_routes(client):
    for url in ("/", "/home", "/register", "/login"):
        assert client.get(url).status_code == 200, url
    for url in ("/lessons", "/student-dashboard"):
        assert client.get(url).status_code == 302, url
    assert client.get("/api/me/progress").status_code == 401
    assert client.get("/api/me/lessons/devops").status_code == 401


def test_all_learning_pages_and_static_assets(client):
    register_and_login(client)
    urls = ("/lessons", "/lessons/devops-basics", "/lessons/scm-basics",
            "/lessons/git-github", "/lessons/cicd", "/student-dashboard")
    for url in urls:
        response = client.get(url)
        assert response.status_code == 200, url
        content = response.get_data(as_text=True)
        for asset in set(re.findall(r'(?:href|src)=["\'](/static/[^"\']+)["\']', content)):
            assert client.get(asset).status_code == 200, f"Broken asset: {asset} from {url}"


def test_quiz_xp_badges_persist_without_duplicate_rewards(client):
    register_and_login(client)
    headers = api_csrf(client)
    for module in REQUIRED:
        quiz = client.post(f"/api/me/quizzes/{module}",
                           json={"answers": correct_answers(module)}, headers=headers)
        assert quiz.status_code == 200, (module, quiz.get_json())
        assert quiz.get_json()["score"] == 8
        for section in REQUIRED[module]:
            lesson = client.post(f"/api/me/lessons/{module}",
                                 json={"section_key": section, "completed": True}, headers=headers)
            assert lesson.status_code == 200, (module, section, lesson.get_json())
        assert client.get(f"/api/me/lessons/{module}").get_json()["total_sections"] == len(REQUIRED[module])

    result = client.get("/api/me/progress").get_json()
    assert result["completed_modules"] == 4
    assert result["total_xp"] == 500
    assert result["level"] == 6
    assert result["overall_progress"] == 100
    assert len(result["badges"]) == 5

    for module in REQUIRED:
        again = client.post(f"/api/me/quizzes/{module}",
                            json={"answers": correct_answers(module)}, headers=headers)
        assert again.status_code == 200
        assert again.get_json()["total_xp"] == 500

    assert client.get("/api/me/progress").get_json()["total_xp"] == 500


def test_scores_are_isolated_between_students(client):
    register_and_login(client, "qa_first")
    headers = api_csrf(client)
    answer = client.post("/api/me/quizzes/devops",
                         json={"answers": correct_answers("devops")}, headers=headers)
    assert answer.status_code == 200
    assert client.get("/api/me/progress").get_json()["total_xp"] == 50

    logout = client.post("/logout", data={"csrf_token": headers["X-CSRFToken"]})
    assert logout.status_code == 302
    assert client.get("/api/me/progress").status_code == 401

    register_and_login(client, "qa_second")
    second = client.get("/api/me/progress").get_json()
    assert second["total_xp"] == 0
    assert second["completed_modules"] == 0


def test_reject_quiz_requests_without_valid_csrf(client):
    register_and_login(client)
    answers = correct_answers("devops")
    assert client.post("/api/me/quizzes/devops", json={"answers": answers}).status_code == 400
    headers = api_csrf(client)
    assert client.post("/api/me/quizzes/devops", json={"answers": answers[:4]}, headers=headers).status_code == 400
