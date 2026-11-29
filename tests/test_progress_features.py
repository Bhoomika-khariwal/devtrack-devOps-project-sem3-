"""Tests for the independent progress activity blueprint, using a temporary DB."""
import sqlite3
from pathlib import Path

from flask import Flask
from flask_login import LoginManager, UserMixin
import pytest
from progress_features import activity_bp
from progress_api import progress_bp

ROOT = Path(__file__).resolve().parents[1]

class Student(UserMixin):
    def __init__(self, id):
        self.id = str(id)

@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.delenv('DEVTRACK_DB_PATH', raising=False)
    app = Flask(__name__, instance_path=str(tmp_path))
    app.config.update(TESTING=True, SECRET_KEY='isolated-test-key')
    login_manager = LoginManager()
    login_manager.init_app(app)

    @login_manager.user_loader
    def get_user(id):
        return Student(id) if id in {'1', '2'} else None

    app.register_blueprint(activity_bp)
    app.register_blueprint(progress_bp)

    with sqlite3.connect(str(tmp_path / 'devtrack.db')) as db:
        db.executescript('''
            CREATE TABLE students(id INTEGER PRIMARY KEY, username TEXT NOT NULL);
            INSERT INTO students VALUES (1, 'student-one'), (2, 'student-two');
        ''')
        db.executescript((ROOT/'database'/'progress_schema.sql').read_text(encoding='utf-8'))
        db.executescript((ROOT/'database'/'lesson_sections_addon.sql').read_text(encoding='utf-8'))
    return app

@pytest.fixture
def client(app):
    return app.test_client()


def login(client, user='1'):
    with client.session_transaction() as session:
        session['_user_id'] = user
        session['_fresh'] = True


def correct_answers(module='devops'):
    from progress_features import BANK
    return [{'question': q['question'], 'answer': q['correct_answer']}
            for q in BANK[module][:8]]


def test_login_required(client):
    assert client.get('/api/me/lessons/devops').status_code == 401
    assert client.post('/api/me/quizzes/devops', json={'answers': correct_answers()}).status_code == 401


def test_quiz_validated_and_awarded_once(client):
    login(client)
    data = client.post('/api/me/quizzes/devops', json={'answers': correct_answers()}).get_json()
    assert data['ok'] is True
    assert data['score'] == 8
    assert data['total_xp'] == 50
    assert data['level'] == 1
    again = client.post('/api/me/quizzes/devops', json={'answers': correct_answers()}).get_json()
    assert again['total_xp'] == 50
    progress = client.get('/api/me/progress').get_json()
    assert progress['modules'][0]['best_quiz_score'] == 8
    assert 'quiz_champion' in progress['badges']


def test_reject_invalid_and_duplicate_question(client):
    login(client)
    assert client.post('/api/me/quizzes/devops', json={'answers': []}).status_code == 400
    answers = correct_answers()
    answers[1] = answers[0]
    assert client.post('/api/me/quizzes/devops', json={'answers': answers}).status_code == 400
    assert client.post('/api/me/quizzes/devops', json={'answers': [dict(question='unknown',answer='x')]*8}).status_code == 400
    assert client.post('/api/me/quizzes/wrong', json={'answers': correct_answers()}).status_code == 404


def test_completion_awarded_once_and_isolated(client):
    from progress_features import REQUIRED
    login(client)
    for section in REQUIRED['devops']:
        response = client.post('/api/me/lessons/devops', json={'section_key': section, 'completed': True})
        assert response.status_code == 200
    response = client.post('/api/me/quizzes/devops', json={'answers': correct_answers()})
    assert response.status_code == 200
    assert response.get_json()['total_xp'] == 100
    status = client.get('/api/me/progress').get_json()
    assert status['completed_modules'] == 1
    assert status['overall_progress'] == 25
    assert 'first_steps' in status['badges']
    assert client.post('/api/me/lessons/devops', json={'section_key': REQUIRED['devops'][0], 'completed': False}).status_code == 409
    login(client, '2')
    other = client.get('/api/me/progress').get_json()
    assert other['total_xp'] == 0
    assert other['completed_modules'] == 0
