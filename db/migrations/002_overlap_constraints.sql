-- ============================================================================
-- CompuLab 002 - Restricciones de exclusión temporal (btree_gist)
--
-- Segunda línea de defensa de ADR-003: el dominio ya rechaza los traslapes,
-- pero si dos procesos/réplicas validan a la vez (TOCTOU) el motor rechaza la
-- segunda escritura. El adaptador traduce la violación a OverlapError (409).
-- Los rangos son semiabiertos '[)': 10:00-12:00 y 12:00-14:00 no chocan.
-- ============================================================================

-- btree_gist es una extensión "trusted" desde PostgreSQL 13: el dueño de la
-- base de datos puede crearla sin ser superusuario.
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- RN 3.2.1: a nadie se le asigna un turno que se traslape con otro que ya
-- tenga, aunque sean de laboratorios o campus distintos. Igual que
-- ShiftAssignmentDomainService, solo cuentan los turnos SCHEDULED.
ALTER TABLE shifts
    ADD CONSTRAINT ex_shifts_assistant_no_overlap
    EXCLUDE USING gist (
        assistant_id WITH =,
        tsrange(day_date + start_time, day_date + end_time, '[)') WITH &&
    )
    WHERE (status = 'SCHEDULED');

-- CU-09: una máquina no puede tener dos reservas que la ocupen a la vez
-- (ocupan: ACTIVE y CHECKED_IN, igual que Reservation.is_occupying()).
ALTER TABLE reservations
    ADD CONSTRAINT ex_reservations_machine_no_overlap
    EXCLUDE USING gist (
        machine_id WITH =,
        tsrange(day_date + start_time, day_date + end_time, '[)') WITH &&
    )
    WHERE (status IN ('ACTIVE', 'CHECKED_IN'));
