# 09. Comportamiento

Diagramas de secuencia de los tres casos de uso programados y de tres flujos que los complementan (ausencias, turnos que terminan sin marca y máquina fuera de servicio), y diagramas de estado de las entidades. Los nombres de métodos son los del código; las extensiones usan los IDs del [capítulo 02](02-casos-de-uso.md).

## 1. Secuencias

### 1.1 CU-04 Asignar turno

```mermaid
sequenceDiagram
    autonumber
    actor C as Coordinador
    participant W as routes.assign_shift
    participant UC as AssignShiftUseCase
    participant R as Repositorios
    participant K as ClockPort
    participant S as ShiftAssignmentDomainService
    participant N as NotificationPort

    C->>W: POST /api/shifts/assign
    W->>UC: execute(AssignShiftCommand)
    UC->>R: coordinador, laboratorio y asistente por id
    UC->>K: now()
    opt EXT-7 el turno empieza antes de now, termina aquí
        UC-->>W: InvariantViolationError, 400
    end
    UC->>R: list_by_lab_and_date(lab_id, day_date)
    UC->>R: list_by_assistant_and_week(assistant_id, iso_year, iso_week)
    UC->>S: assign_shift(...)
    alt EXT-1 coordinador de otro laboratorio
        S-->>W: AuthorizationError, 403
    else EXT-2 asistente inactivo
        S-->>W: InactiveAssistantError, 409
    else EXT-6 el laboratorio ya tiene turno en esa franja
        S-->>W: OverlapError, 409
    else EXT-3 el asistente ya tiene turno, en cualquier laboratorio
        S-->>W: OverlapError, 409
    else EXT-4 pasa el tope semanal
        S-->>W: WeeklyCapExceededError, 409
    else EXT-5 fuera de disponibilidad sin aceptación
        S-->>W: AvailabilityRejectedError, 409
    else reglas cumplidas
        S-->>UC: Shift SCHEDULED
        UC->>R: save(shift)
        UC->>N: notify(assistant_id, turno asignado)
        UC-->>W: AssignShiftResult
        W-->>C: 201 con el turno
    end
```

En PostgreSQL, si otra solicitud guardó un turno traslapado del mismo asistente entre el paso de validación y `save`, la restricción `ex_shifts_assistant_no_overlap` rechaza la escritura y la respuesta es también 409 `OVERLAP_ERROR`.

### 1.2 CU-09 Reservar máquina

```mermaid
sequenceDiagram
    autonumber
    actor E as Estudiante
    participant W as routes.create_reservation
    participant UC as ReserveMachineUseCase
    participant D as IdentityDirectoryPort
    participant K as ClockPort
    participant R as Repositorios
    participant S as MachineReservationDomainService
    participant N as NotificationPort

    E->>W: POST /api/reservations
    W->>W: settle_expired_reservations
    W->>UC: execute(ReserveMachineCommand)
    UC->>D: get_student(student_id)
    UC->>R: laboratorio y máquina por id
    UC->>K: now()
    UC->>R: turnos del laboratorio ese día
    UC->>R: reservas de la máquina ese día
    UC->>R: reservas del estudiante
    UC->>S: reserve_machine(...)
    alt EXT-7 empieza en el pasado
        S-->>W: InvariantViolationError, 400
    else EXT-1 máquina de otro laboratorio o fuera de servicio
        S-->>W: InvariantViolationError 400 o MachineUnavailableError 409
    else EXT-2 los turnos no cubren toda la franja
        S-->>W: LabClosedError, 409
    else EXT-6 máquina ocupada en la franja
        S-->>W: OverlapError, 409
    else EXT-4 o EXT-5 ya tiene reserva activa o pasa de 6 h
        S-->>W: ReservationLimitError, 409
    else EXT-3 más de 2 h, lo rechaza el constructor de Reservation
        S-->>W: InvariantViolationError, 400
    else reglas cumplidas
        S-->>UC: Reservation ACTIVE
        UC->>R: save(reservation)
        UC->>N: notify(student_id, reserva confirmada)
        W-->>E: 201 con la reserva
    end
```

La apertura del laboratorio (`_is_lab_open_during`) ordena los turnos `SCHEDULED` del día por hora de inicio y avanza un cursor `covered_until` desde el inicio de la franja: si el siguiente turno empieza después del cursor hay un hueco y se detiene. La franja está abierta si el cursor llega a su fin (CU09-POS-1b, CU09-EXT-2).

### 1.3 CU-10 Liberación automática por ausencia (y protección por turno sin asistente)

```mermaid
sequenceDiagram
    autonumber
    participant T as Disparador
    participant St as settle_expired_reservations
    participant UC as ReleaseNoShowReservationsUseCase
    participant K as ClockPort
    participant R as Repositorios
    participant N as NotificationPort

    T->>St: arranque, GET /api/state, antes de reservar, de cambiar una máquina, de marcar asistencia o de cerrar el mes
    St->>UC: execute()
    UC->>K: now()
    UC->>R: list_active_before(now menos 15 min)
    loop cada reserva con is_no_show(now)
        UC->>R: turnos que cubren la reserva y sus marcas de asistencia
        alt algún turno que la cubre tiene marca de asistencia
            UC->>UC: release_no_show(now)
            UC->>R: save(reserva RELEASED_NO_SHOW)
            UC->>N: notify(student_id, reserva liberada)
        else ningún turno que la cubre tuvo marca de asistencia
            UC->>UC: cancel_by_system()
            UC->>R: save(reserva CANCELLED_BY_SYSTEM)
            UC->>N: notify(student_id, "Reserva cancelada: turno sin asistente")
            UC->>N: notify(coordinadores, alerta de reserva afectada por turno sin asistente)
        end
    end
    St->>St: turnos que terminaron sin marca (sección 1.4)
    St->>R: reservas CHECKED_IN cuya franja terminó pasan a COMPLETED
```

Como la liberación corre en cada lectura del estado, una reserva vencida no se ve como ocupada aunque nadie llame a `POST /api/reservations/release-noshows`. Si el laboratorio nunca abrió porque ningún turno que cubría la franja tuvo marca de asistencia, `ReleaseNoShowReservationsUseCase` evita culpar al estudiante como `RELEASED_NO_SHOW`: cancela la reserva vía `cancel_by_system()` con el asunto `"Reserva cancelada: turno sin asistente"` y alerta a los coordinadores correspondientes. La prueba de API `test_noshow_is_released_automatically_after_grace_period` comprueba que a los 15 minutos sigue activa y al minuto 16 está liberada con aviso al estudiante.

### 1.4 CU-07 Turno que termina sin marca de entrada

```mermaid
sequenceDiagram
    autonumber
    participant St as settle_expired_reservations
    participant UC as MarkUncoveredShiftsUseCase
    participant K as ClockPort
    participant R as Repositorios
    participant N as NotificationPort

    St->>UC: execute(), después de liberar las ausencias
    UC->>K: now()
    UC->>R: list_scheduled_ended_by(now)
    loop cada turno SCHEDULED que ya terminó
        alt tiene marca, o su mes ya está cerrado
            UC->>UC: no lo toca
        else nadie marcó entrada
            UC->>UC: mark_uncovered()
            UC->>R: save(turno UNCOVERED)
            UC->>N: notify(coordinador del laboratorio y de soporte, turno no cubierto)
            loop reservas ACTIVE del laboratorio que se cruzan con el turno
                opt ningún turno SCHEDULED o COMPLETED cubre ya toda su franja
                    UC->>R: cancel_by_system() y save
                    UC->>N: notify(student_id, reserva cancelada)
                end
            end
        end
    end
```

Corre en cada lectura del estado, así que el aviso sale en cuanto alguien consulta después del fin del turno; volver a correrlo no repite avisos porque el turno ya no está `SCHEDULED`. Como las ausencias se liberan primero, las reservas que siguen `ACTIVE` son las que empezaron hace menos de 15 minutos y continúan en otro turno: se cancelan porque una parte de su franja quedó sin asistente. Un turno que ya terminó tampoco acepta una entrada tardía. Con el reloj real, los datos de la demo que ya quedaron en el pasado se asientan sin avisos al crear la base (`_settle_seed_history`). Pruebas: `tests/test_uncovered_shifts.py` y `test_shift_ending_without_checkin_becomes_uncovered_and_notifies`.

### 1.5 CU-08 Máquina fuera de servicio

```mermaid
sequenceDiagram
    autonumber
    actor A as Asistente o coordinador
    participant W as routes.toggle_machine_status
    participant UC as ChangeMachineStatusUseCase
    participant K as ClockPort
    participant R as Repositorios
    participant M as Machine
    participant N as NotificationPort

    A->>W: POST /api/machines/toggle-status (machine_id, actor_id)
    W->>W: settle_expired_reservations
    W->>UC: execute(ChangeMachineStatusCommand)
    UC->>R: máquina por id
    UC->>K: now()
    alt la máquina estaba en servicio
        UC->>R: marcas abiertas y turnos del actor en ese laboratorio
        alt el actor no es el asistente de turno en ese laboratorio
            UC-->>W: AuthorizationError, 403
        else asistente de turno
            UC->>M: mark_out_of_service()
            UC->>R: save(machine)
            loop reservas de la máquina ACTIVE que no han terminado
                UC->>R: cancel_by_system() y save
                UC->>N: notify(student_id, reserva cancelada)
            end
            W-->>A: 200, máquina, cancelled_reservation_ids, notifications
        end
    else estaba fuera de servicio
        alt no es el asistente de turno ni un coordinador que administre el laboratorio
            UC-->>W: AuthorizationError, 403
        else autorizado
            UC->>M: mark_repaired()
            UC->>R: save(machine)
            W-->>A: 200, máquina, listas vacías
        end
    end
```

"De turno" significa que el asistente tiene una marca abierta en ese laboratorio, o un turno `SCHEDULED` ahí que va desde 15 minutos antes de su inicio hasta su fin (la misma ventana en la que puede marcar entrada). Las reservas con llegada registrada (`CHECKED_IN`) no se cancelan: el estudiante ya está usando la máquina y el asistente resuelve en el sitio. Las que ya terminaron tampoco; si nadie llegó, quedan como `RELEASED_NO_SHOW`. Si la máquina no existe, `NotFoundError` (404).

### 1.6 CU-12 Cerrar el mes

```mermaid
sequenceDiagram
    autonumber
    actor S as Coordinador de soporte
    participant W as routes.close_payroll_month
    participant UC as CloseMonthUseCase
    participant K as ClockPort
    participant R as Repositorios
    participant P as PayrollConsolidationDomainService
    participant X as BecasFileExportPort
    participant N as NotificationPort

    S->>W: POST /api/payroll/close
    W->>W: settle_expired_reservations
    W->>UC: execute(CloseMonthCommand)
    UC->>R: coordinador por id
    UC->>K: now()
    alt EXT-6 no es SUPPORT_COORDINATOR
        UC-->>W: AuthorizationError, 403, sin avisos
    else EXT-2 antes del día 1 del mes siguiente
        UC-->>W: MonthClosureError, 409
    else EXT-1 el mes ya tiene cierre
        UC-->>W: MonthClosureError, 409
    else EXT-3 sin tarifa vigente
        UC-->>W: MonthClosureError, 409
    else se puede cerrar
        UC->>R: marcas del mes y asistentes
        loop cada shift_id distinto de las marcas
            UC->>R: ShiftRepository.get_by_id(shift_id)
        end
        alt EXT-5 una marca sin turno
            UC-->>W: MonthClosureError, 409, sin avisos
        else turnos encontrados
            UC->>R: marcas del mes anterior en semanas ISO compartidas
            UC->>P: consolidate_month(..., shifts_by_id, prior_week_records)
            alt EXT-4 hay una marca abierta
                P-->>W: MonthClosureError, 409
            else consolidado
                P-->>UC: líneas, total, horas sobre el tope
                UC->>X: export_monthly_payroll(...)
                UC->>R: save(MonthlyClosure)
                opt hubo horas sobre el tope
                    UC->>N: aviso de horas no pagadas a cada coordinador de soporte
                end
                UC->>N: aviso de mes cerrado
                W-->>S: 200 con cierre, CSV y avisos
            end
        end
    end
```

#### Consolidación por asistente y semana

```mermaid
flowchart TD
    A["Marcas del mes agrupadas por asistente y semana ISO"] --> B["tope restante = weekly_hours_cap menos horas del mes anterior en esa semana, mínimo 0"]
    B --> C["Tomar la siguiente marca en orden de entrada"]
    C --> D["pagadas = mínimo entre horas trabajadas y tope restante"]
    D --> E["exceso = trabajadas menos pagadas, tope restante baja"]
    E --> F{"¿El turno de la marca empieza a las 18:00 o después, o en fin de semana?"}
    F -->|"sí"| G["pagadas suman a surcharge_hours"]
    F -->|"no"| H["pagadas suman a regular_hours"]
    G --> I["exceso suma a unpaid_excess_hours"]
    H --> I
    I --> J{"¿Quedan marcas en la semana?"}
    J -->|"sí"| C
    J -->|"no"| K["Monto = regulares x tarifa + recargo x tarifa con recargo"]
```

Ejemplo de CU12-POS-3b (tope 10 h): la semana ISO 49 de 2026 va del lunes 30 de noviembre al domingo 6 de diciembre. El asistente trabajó 6 h el 30 de noviembre y 8 h entre el 1 y el 3 de diciembre. Noviembre paga sus 6 h. Diciembre arranca esa semana con 4 h de tope, paga 4 y deja 4 sin pagar; la semana 50 empieza con tope completo.

## 2. Estados

### 2.1 Turno (`Shift`)

```mermaid
stateDiagram-v2
    [*] --> SCHEDULED : assign_shift (CU-04)
    SCHEDULED --> COMPLETED : mark_completed()
    SCHEDULED --> UNCOVERED : mark_uncovered()
    COMPLETED --> [*]
    UNCOVERED --> [*]
```

Solo un turno `SCHEDULED` cuenta para la apertura del laboratorio y para los traslapes. `MarkUncoveredShiftsUseCase` dispara `mark_uncovered()` cuando un turno termina sin marca de entrada (sección 1.4); un turno con marca o `COMPLETED` no cambia. Sigue en diseño quién dispara el resto: que una renuncia o baja pase a `UNCOVERED` los turnos futuros del asistente (CU-03) y que un turno con marca pase a `COMPLETED` (hoy solo lo usan los datos de la demo).

### 2.2 Reserva (`Reservation`)

```mermaid
stateDiagram-v2
    [*] --> ACTIVE : reserve_machine (CU-09)
    ACTIVE --> CHECKED_IN : check_in(now), hasta 15 min después del inicio
    ACTIVE --> RELEASED_NO_SHOW : release_no_show(now), pasados 15 min
    ACTIVE --> CANCELLED_BY_STUDENT : cancel_by_student()
    ACTIVE --> CANCELLED_BY_SYSTEM : cancel_by_system(), máquina fuera de servicio o turno no cubierto
    CHECKED_IN --> COMPLETED : complete(), al terminar la franja
    CHECKED_IN --> CANCELLED_BY_SYSTEM : cancel_by_system()
    RELEASED_NO_SHOW --> [*]
    CANCELLED_BY_STUDENT --> [*]
    CANCELLED_BY_SYSTEM --> [*]
    COMPLETED --> [*]
```

`ACTIVE` y `CHECKED_IN` ocupan la máquina (`is_occupying`). `ACTIVE`, `CHECKED_IN` y `COMPLETED` cuentan para las seis horas semanales (`counts_toward_weekly_limit`). La entidad permite `cancel_by_system` desde `CHECKED_IN`, pero la ruta de máquina fuera de servicio y el turno no cubierto solo cancelan reservas `ACTIVE`.

### 2.3 Máquina (`Machine`)

```mermaid
stateDiagram-v2
    [*] --> IN_SERVICE
    IN_SERVICE --> OUT_OF_SERVICE : mark_out_of_service(), cancela reservas pendientes y avisa
    OUT_OF_SERVICE --> IN_SERVICE : mark_repaired()
```

### 2.4 Asistente (`Assistant`)

```mermaid
stateDiagram-v2
    [*] --> ACTIVE : admitido (CU-02, diseño)
    ACTIVE --> RESIGNED : resign()
    ACTIVE --> DISMISSED : dismiss()
    RESIGNED --> [*]
    DISMISSED --> [*]
```

`update_weekly_cap` no cambia el estado. Un asistente que no está `ACTIVE` no recibe turnos (CU04-EXT-2); la pantalla lo muestra pero no deja elegirlo.

### 2.5 Mes de planilla

```mermaid
stateDiagram-v2
    [*] --> ABIERTO
    ABIERTO --> CERRABLE : llega el día 1 del mes siguiente
    CERRABLE --> CERRABLE : cierre rechazado (EXT-3, EXT-4, EXT-5, EXT-6)
    CERRABLE --> CERRADO : CloseMonthUseCase guarda MonthlyClosure
    CERRADO --> [*]
```

`ABIERTO` y `CERRABLE` no son un atributo; se derivan de la fecha del reloj y de la existencia de un `MonthlyClosure`. En `CERRADO`, un nuevo intento da CU12-EXT-1 y la base rechaza cambios a turnos y marcas de ese mes.

### 2.6 Diseño: postulación

```mermaid
stateDiagram-v2
    [*] --> SUBMITTED : postularse (CU-01)
    SUBMITTED --> INTERVIEW_SCHEDULED : citar a entrevista
    SUBMITTED --> REJECTED : rechazar sin entrevista
    SUBMITTED --> WITHDRAWN : el estudiante la retira
    INTERVIEW_SCHEDULED --> ADMITTED : admitir con categoría y tope
    INTERVIEW_SCHEDULED --> REJECTED : rechazar
    ADMITTED --> [*]
    REJECTED --> [*]
    WITHDRAWN --> [*]
```

### 2.7 Diseño: oferta de cambio de turno (`ShiftOffer`)

```mermaid
stateDiagram-v2
    [*] --> OPEN : el asistente ofrece su turno
    OPEN --> TAKEN : otro asistente del laboratorio la toma
    OPEN --> WITHDRAWN : quien ofreció la retira
    OPEN --> EXPIRED : faltan 24 h para el turno
    TAKEN --> APPROVED : el coordinador aprueba y pasan traslape y tope
    TAKEN --> REJECTED : el coordinador rechaza o fallan las validaciones
    TAKEN --> EXPIRED : faltan 24 h sin decisión
    APPROVED --> [*]
    REJECTED --> [*]
    WITHDRAWN --> [*]
    EXPIRED --> [*]
```

Al aprobar, el turno cambia de `assistant_id`. Al vencer o al ser rechazada, el turno sigue siendo responsabilidad de quien lo ofreció. La expiración se calcula con `ClockPort`, igual que la tolerancia de 15 minutos.
