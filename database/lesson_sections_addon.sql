-- Additional table for real lesson-section progress. Keeps all existing data.
CREATE TABLE IF NOT EXISTS student_lesson_sections (
    user_id INTEGER NOT NULL,
    module_key TEXT NOT NULL CHECK(module_key IN ('devops','scm','git','cicd')),
    section_key TEXT NOT NULL,
    PRIMARY KEY (user_id,module_key,section_key),
    FOREIGN KEY (user_id) REFERENCES students(id) ON DELETE CASCADE
);
