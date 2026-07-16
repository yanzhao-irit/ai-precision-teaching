-- Migration : entraînement autonome (self-practice)
-- A exécuter UNE SEULE FOIS sur une base déjà existante :
--   cat backend/db/migrate_add_practice.sql | docker compose exec -T postgres psql -U postgres -d ai_precision_teaching

CREATE TABLE IF NOT EXISTS practice_attempt (
    attempt_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    student_id     BIGINT NOT NULL REFERENCES student(student_id),
    course_id      BIGINT NOT NULL REFERENCES course(course_id),
    question_id    BIGINT NOT NULL REFERENCES question(question_id),
    kp_id          BIGINT REFERENCES knowledge_point(kp_id),
    student_answer TEXT,
    is_correct     BOOLEAN,
    answered_at    TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_practice_student ON practice_attempt(student_id, course_id);
CREATE INDEX IF NOT EXISTS idx_practice_course  ON practice_attempt(course_id);
