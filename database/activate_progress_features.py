"""One-time local migration for DevTrack lesson progress; backup before writes."""
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'instance' / 'devtrack.db'
SQL = ROOT / 'database' / 'lesson_sections_addon.sql'
MAIN_SCHEMA = ROOT / 'database' / 'progress_schema.sql'

if not DB.is_file():
    raise SystemExit(f'STOP: Existing DevTrack authentication DB not found: {DB}')
if not SQL.is_file() or not MAIN_SCHEMA.is_file():
    raise SystemExit('STOP: Missing SQL schema in database folder.')

with sqlite3.connect(str(DB)) as connection:
    students = connection.execute('PRAGMA table_info(students)').fetchall()
    if not any(col[1] == 'id' and col[5] > 0 for col in students):
        raise SystemExit('STOP: Existing students table is missing or has no ID primary key.')
    required = {'student_module_progress', 'student_quiz_attempts', 'student_xp_awards', 'student_badges'}
    present = {x[0] for x in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not required.issubset(present):
        raise SystemExit(f'STOP: Run python database/init_progress_db.py first. Missing: {required-present}')
    destination = DB.with_name('devtrack_before_checkpoint4_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.db')
    with sqlite3.connect(str(destination)) as backup:
        connection.backup(backup)
    print('Backup saved:', destination)
    connection.execute('PRAGMA foreign_keys=ON')
    connection.executescript(SQL.read_text(encoding='utf-8'))
    present = {x[0] for x in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'student_lesson_sections' not in present:
        raise SystemExit('STOP: New table creation failed.')
    print('SUCCESS: Existing accounts preserved; lesson progress table is ready.')
