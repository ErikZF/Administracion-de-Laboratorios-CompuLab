-- ============================================================================
-- CompuLab 004 - Persistent notifications and payroll line student_id
--
-- 1. Stores notifications in PostgreSQL so they survive restarts and are shared
--    across Gunicorn workers.
-- 2. Persists assistant student_id on payroll_lines so Becas CSV regeneration
--    after restart keeps the institutional student ID.
-- ============================================================================

CREATE TABLE notifications (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recipient_id  TEXT COLLATE "C" NOT NULL CHECK (btrim(recipient_id) <> ''),
    subject       TEXT NOT NULL,
    body          TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_notifications_recipient ON notifications (recipient_id, id);

ALTER TABLE payroll_lines
    ADD COLUMN student_id TEXT COLLATE "C" NOT NULL DEFAULT '';
