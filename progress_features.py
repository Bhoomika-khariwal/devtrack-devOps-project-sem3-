"""Student-specific lesson progress and server-graded quiz attempts.

Uses existing Flask-Login identity and the same SQLite DB as registration.
No arbitrary browser-supplied XP/score is accepted. CSRFProtect in app.py
requires X-CSRFToken for POST requests.
"""
import json
import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user

activity_bp = Blueprint('progress_activity', __name__)
BANK_FILE = Path(__file__).resolve().parent / 'data' / 'quiz_bank.json'
BANK = json.loads(BANK_FILE.read_text(encoding='utf-8'))
REQUIRED = {
    'devops': [f'devops-lesson-{i}' for i in range(1, 11)],
    'scm': ['scm:' + x for x in ('introduction','objectives','items','process','baselines','version-control','vcs-types','change-control','branching','comparison','workflow','practice')],
    'git': ['git:' + x for x in ('intro','setup','architecture','repository','commits','branches','merging','remotes','collaboration','undo','advanced','platforms','simulator','practice')],
    'cicd': ['cicd:' + x for x in ('intro','comparison','pipeline','actions','yaml','triggers','secrets','testing','deploy','monitor','simulator','practice')],
}
PASS = 0.60
HIGH_SCORE = 0.80


@contextmanager
def db_connection():
    default = str(Path(current_app.instance_path) / 'devtrack.db')
    path = os.environ.get('DEVTRACK_DB_PATH', default)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_user(module_id):
    if not current_user.is_authenticated:
        return jsonify(error='Login required'), 401
    if module_id not in REQUIRED:
        return jsonify(error='Unknown module'), 404
    return None


def award(db, user_id, key, points):
    db.execute('INSERT OR IGNORE INTO student_xp_awards (user_id,award_key,points) VALUES (?,?,?)',
               (user_id,key,points))


def recalculate(db, user_id, module_id):
    """Update module progress; grant completion once if quiz passed and all lessons done."""
    all_keys = REQUIRED[module_id]
    row = db.execute('SELECT COUNT(*) AS n FROM student_lesson_sections WHERE user_id=? AND module_key=?',
                     (user_id,module_id)).fetchone()
    count = min(row['n'],len(all_keys))
    scores = db.execute('SELECT score,total_questions FROM student_quiz_attempts WHERE user_id=? AND module_key=?',
                        (user_id,module_id)).fetchall()
    passed = any(score['score'] / score['total_questions'] >= PASS for score in scores)
    progress = round(80 * count / len(all_keys) + (20 if passed else 0))
    complete = count == len(all_keys) and passed
    if complete:
        progress = 100
        award(db, user_id, f'module:{module_id}', 50)
    db.execute('''INSERT INTO student_module_progress(user_id,module_key,progress_percent,completed_at)
                  VALUES (?,?,?,CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE NULL END)
                  ON CONFLICT(user_id,module_key) DO UPDATE SET progress_percent=excluded.progress_percent,
                  completed_at=CASE WHEN excluded.progress_percent=100
                       THEN COALESCE(student_module_progress.completed_at,CURRENT_TIMESTAMP)
                       ELSE student_module_progress.completed_at END''',
               (user_id,module_id,progress,complete))
    done = db.execute('SELECT COUNT(*) FROM student_module_progress WHERE user_id=? AND progress_percent=100',
                      (user_id,)).fetchone()[0]
    if done == 4:
        award(db,user_id,'all-modules-complete',100)
    xp = db.execute('SELECT COALESCE(SUM(points),0) FROM student_xp_awards WHERE user_id=?',
                    (user_id,)).fetchone()[0]
    badges = []
    if done>=1: badges.append('first_steps')
    if done>=2: badges.append('learning_explorer')
    if done==4: badges.append('devops_master')
    if xp>=500: badges.append('xp_champion')
    high = db.execute('''SELECT 1 FROM student_quiz_attempts WHERE user_id=?
                         AND 5*score >= 4*total_questions LIMIT 1''',(user_id,)).fetchone()
    if high: badges.append('quiz_champion')
    for key in badges:
        db.execute('INSERT OR IGNORE INTO student_badges(user_id,badge_key) VALUES (?,?)', (user_id,key))
    return progress


@activity_bp.route('/api/me/lessons/<module_id>', methods=['GET','POST'])
def lessons_state(module_id):
    problem = check_user(module_id)
    if problem: return problem
    user_id = int(current_user.get_id())
    with db_connection() as db:
        if request.method == 'GET':
            rows = db.execute('SELECT section_key FROM student_lesson_sections WHERE user_id=? AND module_key=?',
                              (user_id,module_id)).fetchall()
            return jsonify(completed_sections=[r['section_key'] for r in rows], total_sections=len(REQUIRED[module_id]))
        payload = request.get_json(silent=True)
        if not isinstance(payload,dict): return jsonify(error='JSON body required'),400
        section = payload.get('section_key')
        completed = payload.get('completed')
        if section not in REQUIRED[module_id] or not isinstance(completed,bool):
            return jsonify(error='Invalid section or completion state'),400
        db.execute('BEGIN IMMEDIATE')
        already_complete = db.execute('SELECT progress_percent FROM student_module_progress WHERE user_id=? AND module_key=?',
                                      (user_id,module_id)).fetchone()
        if already_complete and already_complete['progress_percent']==100 and not completed:
            return jsonify(error='Completed modules cannot be undone'),409
        if completed:
            db.execute('INSERT OR IGNORE INTO student_lesson_sections(user_id,module_key,section_key) VALUES (?,?,?)',
                       (user_id,module_id,section))
        else:
            db.execute('DELETE FROM student_lesson_sections WHERE user_id=? AND module_key=? AND section_key=?',
                       (user_id,module_id,section))
        progress = recalculate(db,user_id,module_id)
        db.commit()
        return jsonify(ok=True, module_id=module_id,progress=progress)


@activity_bp.post('/api/me/quizzes/<module_id>')
def submit_quiz(module_id):
    problem = check_user(module_id)
    if problem: return problem
    payload = request.get_json(silent=True)
    if not isinstance(payload,dict) or not isinstance(payload.get('answers'),list):
        return jsonify(error='Answers are required'),400
    answers = payload['answers']
    # Existing quiz UI presents 8 randomized questions per attempt.
    if len(answers)!=8:
        return jsonify(error='Submit exactly 8 questions'),400
    qmap = {q['question']:q for q in BANK[module_id]}
    seen = set()
    score = 0
    for entry in answers:
        if not isinstance(entry,dict): return jsonify(error='Invalid answer'),400
        question = entry.get('question')
        selected = entry.get('answer')
        if not isinstance(question,str) or question not in qmap or question in seen:
            return jsonify(error='Invalid or repeated question'),400
        correct = qmap[question]
        if not isinstance(selected,str) or selected not in correct['options']:
            return jsonify(error='Invalid option'),400
        seen.add(question)
        score += int(selected == correct['correct_answer'])
    user_id=int(current_user.get_id())
    with db_connection() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT INTO student_quiz_attempts(user_id,module_key,score,total_questions) VALUES (?,?,?,?)',
                   (user_id,module_id,score,8))
        if score/8 >= PASS: award(db,user_id,f'quiz-pass:{module_id}',30)
        if score/8 >= HIGH_SCORE: award(db,user_id,f'quiz-80:{module_id}',20)
        progress = recalculate(db,user_id,module_id)
        db.commit()
        total_xp=db.execute('SELECT COALESCE(SUM(points),0) FROM student_xp_awards WHERE user_id=?',
                            (user_id,)).fetchone()[0]
        return jsonify(ok=True,score=score,total_questions=8,passed=score/8>=PASS,
                       progress=progress,total_xp=total_xp,level=total_xp//100+1)
