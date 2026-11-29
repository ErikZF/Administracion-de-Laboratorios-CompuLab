-- ============================================================================
-- CompuLab 003 - Inmutabilidad de meses cerrados (RN 5.3 / CU-12)
--
-- "Un mes cerrado no se vuelve a calcular ni se corrige." Una vez que existe
-- la fila de monthly_closures para (año, mes):
--   * el cierre y sus líneas de planilla no se pueden modificar ni borrar;
--   * no se pueden crear, modificar ni borrar turnos ni marcas de asistencia
--     que caigan en ese mes.
-- Los errores usan SQLSTATE propio 'SG001'; el adaptador lo traduce a
-- MonthClosureError (HTTP 409 MONTH_CLOSURE_ERROR).
--
-- Nota operativa: el reinicio de la demo (POST /api/reset) usa TRUNCATE, que no
-- dispara triggers a nivel de fila. Es una operación administrativa que se
-- puede desactivar en producción con COMPULAB_DEMO_ENDPOINTS=false.
-- ============================================================================

CREATE OR REPLACE FUNCTION compulab_month_is_closed(target_day DATE)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM monthly_closures mc
        WHERE mc.year = EXTRACT(YEAR FROM target_day)::SMALLINT
          AND mc.month = EXTRACT(MONTH FROM target_day)::SMALLINT
    );
$$;

CREATE OR REPLACE FUNCTION compulab_forbid_closure_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'El cierre del mes %-% es inmutable', OLD.year, lpad(OLD.month::TEXT, 2, '0')
        USING ERRCODE = 'SG001';
END;
$$;

CREATE OR REPLACE FUNCTION compulab_forbid_closed_month_writes()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    old_day DATE;
    new_day DATE;
BEGIN
    IF TG_TABLE_NAME = 'shifts' THEN
        IF TG_OP <> 'INSERT' THEN old_day := OLD.day_date; END IF;
        IF TG_OP <> 'DELETE' THEN new_day := NEW.day_date; END IF;
    ELSE -- attendance_records
        IF TG_OP <> 'INSERT' THEN old_day := OLD.check_in::DATE; END IF;
        IF TG_OP <> 'DELETE' THEN new_day := NEW.check_in::DATE; END IF;
    END IF;

    IF (old_day IS NOT NULL AND compulab_month_is_closed(old_day))
       OR (new_day IS NOT NULL AND compulab_month_is_closed(new_day)) THEN
        RAISE EXCEPTION 'No se puede modificar % de un mes ya cerrado (%)',
            TG_TABLE_NAME, to_char(COALESCE(new_day, old_day), 'YYYY-MM')
            USING ERRCODE = 'SG001';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_monthly_closures_immutable
    BEFORE UPDATE OR DELETE ON monthly_closures
    FOR EACH ROW EXECUTE FUNCTION compulab_forbid_closure_mutation();

CREATE TRIGGER trg_payroll_lines_immutable
    BEFORE UPDATE OR DELETE ON payroll_lines
    FOR EACH ROW EXECUTE FUNCTION compulab_forbid_closure_mutation();

CREATE TRIGGER trg_shifts_closed_month
    BEFORE INSERT OR UPDATE OR DELETE ON shifts
    FOR EACH ROW EXECUTE FUNCTION compulab_forbid_closed_month_writes();

CREATE TRIGGER trg_attendance_closed_month
    BEFORE INSERT OR UPDATE OR DELETE ON attendance_records
    FOR EACH ROW EXECUTE FUNCTION compulab_forbid_closed_month_writes();
