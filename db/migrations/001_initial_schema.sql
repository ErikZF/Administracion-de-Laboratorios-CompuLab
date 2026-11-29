-- ============================================================================
-- CompuLab 001 - Esquema relacional base (PostgreSQL 14)
--
-- Refleja exactamente lo que lee y escribe compulab.infrastructure.postgres_repos.
-- Los identificadores de negocio (LAB-C1, A-01, SH-101, ...) son las claves
-- primarias y usan COLLATE "C" para que el orden sea byte a byte, igual que el
-- adaptador SQLite. Las fechas/horas del dominio son "naive" (hora local de
-- Costa Rica), por eso se usan DATE, TIME y TIMESTAMP sin zona horaria; las
-- columnas de auditoría (created_at/updated_at) sí usan TIMESTAMPTZ.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Laboratorios y coordinadores
-- ----------------------------------------------------------------------------
CREATE TABLE laboratories (
    lab_id      TEXT COLLATE "C" PRIMARY KEY,
    name        TEXT NOT NULL CHECK (btrim(name) <> ''),
    campus      TEXT NOT NULL CHECK (btrim(campus) <> ''),
    capacity    INTEGER NOT NULL CHECK (capacity > 0),
    -- Orden de inserción: LaboratoryRepository.list_all() lo respeta.
    seq         BIGINT GENERATED ALWAYS AS IDENTITY UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE coordinators (
    coordinator_id   TEXT COLLATE "C" PRIMARY KEY,
    full_name        TEXT NOT NULL CHECK (btrim(full_name) <> ''),
    role             TEXT NOT NULL
                     CHECK (role IN ('SUPPORT_COORDINATOR', 'LAB_COORDINATOR')),
    assigned_lab_id  TEXT COLLATE "C"
                     REFERENCES laboratories (lab_id) ON DELETE RESTRICT,
    email            TEXT NOT NULL DEFAULT '',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Mismo invariante que la entidad Coordinator.
    CONSTRAINT ck_coordinators_role_lab CHECK (
        (role = 'LAB_COORDINATOR' AND assigned_lab_id IS NOT NULL)
        OR (role = 'SUPPORT_COORDINATOR' AND assigned_lab_id IS NULL)
    )
);

CREATE INDEX idx_coordinators_role ON coordinators (role, coordinator_id);

-- ----------------------------------------------------------------------------
-- Asistentes y su disponibilidad declarada
-- ----------------------------------------------------------------------------
CREATE TABLE assistants (
    assistant_id      TEXT COLLATE "C" PRIMARY KEY,
    student_id        TEXT COLLATE "C" NOT NULL CHECK (btrim(student_id) <> ''),
    full_name         TEXT NOT NULL CHECK (btrim(full_name) <> ''),
    category          TEXT NOT NULL CHECK (category IN ('A', 'B')),
    weekly_hours_cap  NUMERIC NOT NULL CHECK (weekly_hours_cap > 0),
    status            TEXT NOT NULL
                      CHECK (status IN ('ACTIVE', 'RESIGNED', 'DISMISSED')),
    email             TEXT NOT NULL DEFAULT '',
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_assistants_status ON assistants (status, assistant_id);

-- Bloques en el orden en que se declararon (position) para devolver la misma
-- tupla que se guardó.
CREATE TABLE assistant_availability (
    assistant_id  TEXT COLLATE "C" NOT NULL
                  REFERENCES assistants (assistant_id) ON DELETE CASCADE,
    position      SMALLINT NOT NULL CHECK (position >= 0),
    lab_id        TEXT COLLATE "C" NOT NULL
                  REFERENCES laboratories (lab_id) ON DELETE RESTRICT,
    weekday       SMALLINT NOT NULL CHECK (weekday BETWEEN 0 AND 6), -- 0 = lunes
    start_time    TIME NOT NULL,
    end_time      TIME NOT NULL,
    PRIMARY KEY (assistant_id, position),
    CHECK (end_time > start_time)
);

-- ----------------------------------------------------------------------------
-- Turnos
-- ----------------------------------------------------------------------------
CREATE TABLE shifts (
    shift_id                       TEXT COLLATE "C" PRIMARY KEY,
    lab_id                         TEXT COLLATE "C" NOT NULL
                                   REFERENCES laboratories (lab_id) ON DELETE RESTRICT,
    assistant_id                   TEXT COLLATE "C" NOT NULL
                                   REFERENCES assistants (assistant_id) ON DELETE RESTRICT,
    day_date                       DATE NOT NULL,
    start_time                     TIME NOT NULL,
    end_time                       TIME NOT NULL,
    status                         TEXT NOT NULL
                                   CHECK (status IN ('SCHEDULED', 'UNCOVERED', 'COMPLETED')),
    accepted_outside_availability  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at                     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (end_time > start_time)
);

-- ShiftRepository.list_by_lab_and_date (apertura del laboratorio, CU-04, CU-09)
CREATE INDEX idx_shifts_lab_day ON shifts (lab_id, day_date, start_time);
-- ShiftRepository.list_by_assistant_and_week (traslapes y tope semanal, CU-04)
CREATE INDEX idx_shifts_assistant_day ON shifts (assistant_id, day_date, start_time);

-- ----------------------------------------------------------------------------
-- Máquinas y reservas
-- ----------------------------------------------------------------------------
CREATE TABLE machines (
    machine_id  TEXT COLLATE "C" PRIMARY KEY,
    lab_id      TEXT COLLATE "C" NOT NULL
                REFERENCES laboratories (lab_id) ON DELETE RESTRICT,
    code        TEXT NOT NULL CHECK (btrim(code) <> ''),
    status      TEXT NOT NULL CHECK (status IN ('IN_SERVICE', 'OUT_OF_SERVICE')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_machines_lab_code UNIQUE (lab_id, code),
    -- Destino de la FK compuesta de reservations: la máquina es de ese laboratorio.
    CONSTRAINT uq_machines_machine_lab UNIQUE (machine_id, lab_id)
);

CREATE TABLE reservations (
    reservation_id  TEXT COLLATE "C" PRIMARY KEY,
    student_id      TEXT COLLATE "C" NOT NULL CHECK (btrim(student_id) <> ''),
    lab_id          TEXT COLLATE "C" NOT NULL
                    REFERENCES laboratories (lab_id) ON DELETE RESTRICT,
    machine_id      TEXT COLLATE "C" NOT NULL,
    day_date        DATE NOT NULL,
    start_time      TIME NOT NULL,
    end_time        TIME NOT NULL,
    status          TEXT NOT NULL CHECK (status IN (
                        'ACTIVE', 'CHECKED_IN', 'RELEASED_NO_SHOW',
                        'CANCELLED_BY_SYSTEM', 'CANCELLED_BY_STUDENT', 'COMPLETED'
                    )),
    -- Momento (reloj del dominio) en que el estudiante hizo la reserva.
    created_at      TIMESTAMP NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_reservations_machine_lab FOREIGN KEY (machine_id, lab_id)
        REFERENCES machines (machine_id, lab_id) ON DELETE RESTRICT,
    CHECK (end_time > start_time),
    -- RN: una reserva no puede pasar de dos horas.
    CONSTRAINT ck_reservations_max_two_hours CHECK (end_time - start_time <= INTERVAL '2 hours')
);

-- ReservationRepository.list_by_machine_and_date
CREATE INDEX idx_reservations_machine_day ON reservations (machine_id, day_date, start_time);
-- ReservationRepository.list_by_student (límite de 6 h semanales)
CREATE INDEX idx_reservations_student_day ON reservations (student_id, day_date, start_time);
-- ReservationRepository.list_active_before (barrido de no-show de 15 min)
CREATE INDEX idx_reservations_active_start ON reservations (day_date, start_time)
    WHERE status = 'ACTIVE';
-- RN: un estudiante no puede tener más de una reserva activa a la vez.
CREATE UNIQUE INDEX uq_reservations_one_occupying_per_student ON reservations (student_id)
    WHERE status IN ('ACTIVE', 'CHECKED_IN');

-- ----------------------------------------------------------------------------
-- Marcas de entrada y salida
-- ----------------------------------------------------------------------------
CREATE TABLE attendance_records (
    record_id     TEXT COLLATE "C" PRIMARY KEY,
    shift_id      TEXT COLLATE "C" NOT NULL
                  REFERENCES shifts (shift_id) ON DELETE RESTRICT,
    assistant_id  TEXT COLLATE "C" NOT NULL
                  REFERENCES assistants (assistant_id) ON DELETE RESTRICT,
    lab_id        TEXT COLLATE "C" NOT NULL
                  REFERENCES laboratories (lab_id) ON DELETE RESTRICT,
    check_in      TIMESTAMP NOT NULL,
    check_out     TIMESTAMP,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (check_out IS NULL OR check_out > check_in)
);

-- AttendanceRepository.list_by_month (cierre de mes, CU-12)
CREATE INDEX idx_attendance_check_in ON attendance_records (check_in);
-- AttendanceRepository.list_by_assistant
CREATE INDEX idx_attendance_assistant_check_in ON attendance_records (assistant_id, check_in);
-- A lo sumo una marca abierta por asistente y por turno (ATTENDANCE_ALREADY_OPEN).
CREATE UNIQUE INDEX uq_attendance_open_per_assistant ON attendance_records (assistant_id)
    WHERE check_out IS NULL;
CREATE UNIQUE INDEX uq_attendance_open_per_shift ON attendance_records (shift_id)
    WHERE check_out IS NULL;

-- ----------------------------------------------------------------------------
-- Tarifas y cierres mensuales (snapshot inmutable)
-- ----------------------------------------------------------------------------
CREATE TABLE tariff_policies (
    policy_id          TEXT COLLATE "C" PRIMARY KEY,
    effective_from     DATE NOT NULL,
    rate_cat_a         NUMERIC(12, 2) NOT NULL CHECK (rate_cat_a >= 0),
    rate_cat_b         NUMERIC(12, 2) NOT NULL CHECK (rate_cat_b >= 0),
    currency           TEXT NOT NULL CHECK (btrim(currency) <> ''),
    surcharge_percent  NUMERIC NOT NULL CHECK (surcharge_percent >= 0),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- get_effective_for() toma la última vigente: dos con la misma fecha serían ambiguas.
    CONSTRAINT uq_tariff_policies_effective_from UNIQUE (effective_from)
);

CREATE TABLE monthly_closures (
    year                      SMALLINT NOT NULL CHECK (year >= 2000),
    month                     SMALLINT NOT NULL CHECK (month BETWEEN 1 AND 12),
    closed_at                 TIMESTAMP NOT NULL,
    closed_by                 TEXT COLLATE "C" NOT NULL
                              REFERENCES coordinators (coordinator_id) ON DELETE RESTRICT,
    export_reference          TEXT NOT NULL CHECK (btrim(export_reference) <> ''),
    total_payout              NUMERIC(14, 2) NOT NULL CHECK (total_payout >= 0),
    currency                  TEXT NOT NULL,
    total_excess_hours        NUMERIC NOT NULL CHECK (total_excess_hours >= 0),
    -- Copia de la política aplicada: el cierre no cambia si la tarifa cambia después.
    tariff_policy_id          TEXT COLLATE "C" NOT NULL
                              REFERENCES tariff_policies (policy_id) ON DELETE RESTRICT,
    tariff_effective_from     DATE NOT NULL,
    tariff_rate_cat_a         NUMERIC(12, 2) NOT NULL,
    tariff_rate_cat_b         NUMERIC(12, 2) NOT NULL,
    tariff_currency           TEXT NOT NULL,
    tariff_surcharge_percent  NUMERIC NOT NULL,
    recorded_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (year, month)
);

CREATE TABLE payroll_lines (
    year                 SMALLINT NOT NULL,
    month                SMALLINT NOT NULL,
    line_no              SMALLINT NOT NULL CHECK (line_no >= 0),
    assistant_id         TEXT COLLATE "C" NOT NULL
                         REFERENCES assistants (assistant_id) ON DELETE RESTRICT,
    assistant_name       TEXT NOT NULL,
    category             TEXT NOT NULL CHECK (category IN ('A', 'B')),
    regular_hours        NUMERIC NOT NULL CHECK (regular_hours >= 0),
    surcharge_hours      NUMERIC NOT NULL CHECK (surcharge_hours >= 0),
    unpaid_excess_hours  NUMERIC NOT NULL CHECK (unpaid_excess_hours >= 0),
    base_rate            NUMERIC(12, 2) NOT NULL CHECK (base_rate >= 0),
    surcharge_rate       NUMERIC(12, 2) NOT NULL CHECK (surcharge_rate >= 0),
    total_pay            NUMERIC(14, 2) NOT NULL CHECK (total_pay >= 0),
    currency             TEXT NOT NULL,
    PRIMARY KEY (year, month, line_no),
    CONSTRAINT fk_payroll_lines_closure FOREIGN KEY (year, month)
        REFERENCES monthly_closures (year, month) ON DELETE RESTRICT,
    CONSTRAINT uq_payroll_lines_assistant UNIQUE (year, month, assistant_id)
);

-- ----------------------------------------------------------------------------
-- Directorio local de estudiantes, credenciales y metadatos de la aplicación
-- ----------------------------------------------------------------------------
CREATE TABLE students (
    student_id  TEXT COLLATE "C" PRIMARY KEY,
    full_name   TEXT NOT NULL,
    email       TEXT NOT NULL,
    active      BOOLEAN NOT NULL
);

CREATE TABLE auth_credentials (
    user_id        TEXT COLLATE "C" PRIMARY KEY,
    password_hash  TEXT NOT NULL
);

CREATE TABLE app_meta (
    key         TEXT COLLATE "C" PRIMARY KEY,
    value       JSONB NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
