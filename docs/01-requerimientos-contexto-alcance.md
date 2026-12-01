# 01. Requerimientos, contexto y alcance

## 1. Contexto

La Escuela de Computación tiene cuatro laboratorios de cómputo en dos campus. Los atienden asistentes estudiantiles con beca, que trabajan por turnos y cobran por hora. Hoy el horario vive en una hoja de cálculo, las postulaciones llegan por correo, los cambios de turno se acuerdan por mensajería y las máquinas se ocupan por orden de llegada. Eso produce cuatro problemas que se repiten cada semestre:

1. Turnos sin cubrir que nadie nota hasta que el laboratorio abre tarde.
2. Cambios de turno que no se registran, así que las horas reportadas a fin de mes no coinciden con las trabajadas.
3. Asistentes que pasan el tope semanal de su beca y se enteran cuando Becas rechaza el reporte.
4. Estudiantes que llegan y no encuentran máquina libre, o encuentran el laboratorio cerrado.

CompuLab ordena cuatro procesos: reclutamiento, horario, uso de máquinas y pago.

### 1.1 Laboratorios de la demo

El enunciado no da nombres ni cantidades de máquinas. Para la semilla de datos (`src/compulab/web/seed.py`) usamos estos valores (3 laboratorios en Cartago y 1 en San Carlos); los identificadores se usan en todo el documento (el prefijo histórico `LAB-SJ2` se conserva por compatibilidad de identificadores y corresponde a Tierra Media en Cartago).

| ID | Nombre | Campus / Sede | Equipos |
| :--- | :--- | :--- | :---: |
| `LAB-C1` | **Lab Rojo** | Campus Central Cartago (B3) | 24 |
| `LAB-C2` | **Lab Azul** | Campus Central Cartago (B3) | 20 |
| `LAB-SJ2` | **Tierra Media** | Campus Central Cartago (B3) | 32 |
| `LAB-SJ1` | **Laboratorio Computación** | Campus Tecnológico Local San Carlos | 18 |

Los laboratorios pueden operar de **lunes a domingo de 07:00 a 21:00**, franja aplicada de forma consistente tanto en el dominio (`Shift`) como en el frontend. Sábados y domingos permanecen abiertos para programación de turnos (habilitando el recargo de fin de semana de RN-15 tanto en el backend como en la interfaz).

### 1.2 Actores

| Actor | Tipo | Qué hace en el sistema |
| :--- | :--- | :--- |
| Coordinador de soporte | Humano | Dirige la Coordinación de Soporte. Abre la convocatoria, entrevista, admite o rechaza, asigna categoría y tope semanal. Ve y modifica el horario de todos los laboratorios. Cierra el mes. |
| Coordinador de laboratorio | Humano | Arma el horario de su laboratorio y aprueba o rechaza los cambios de turno. Solo ve lo suyo. |
| Asistente estudiantil | Humano | Declara disponibilidad al postularse, cubre turnos, ofrece turnos que no puede cubrir, marca entrada y salida con el celular, marca máquinas fuera de servicio. |
| Estudiante | Humano | Reserva una máquina y la usa. Es el actor más numeroso. |
| Directorio institucional | Sistema externo | Lo opera el Centro de Cómputo. Dice quién es quién al iniciar sesión. |
| Oficina de Becas | Sistema externo | Fija el tope semanal de cada asistente (fuera del sistema) y recibe una vez al mes el archivo de pago. |

## 2. Requerimientos funcionales

La columna "Estado" indica si el requerimiento está programado en el núcleo ejecutable o solo diseñado. El enunciado (alcance de implementación) pide programar tres casos de uso de punta a punta: asignar turno, reservar máquina y cerrar el mes; el resto se diseña.

| ID | Requerimiento | CU | Estado |
| :--- | :--- | :--- | :--- |
| RF-01 | Un estudiante se postula indicando bloques horarios y laboratorios en los que podría trabajar. | CU-01 | Diseño |
| RF-02 | El coordinador de soporte registra entrevistas (quién, cuándo, resultado) y admite con categoría y tope semanal, o rechaza. | CU-02 | Diseño |
| RF-03 | Un asistente puede renunciar o ser dado de baja; sus turnos futuros quedan sin cubrir y se avisa para reasignarlos. | CU-03 | Dominio (`Assistant.resign`, `Assistant.dismiss`); sin pantalla |
| RF-04 | El coordinador de soporte registra y corrige el tope semanal de cada asistente. | CU-03 | Dominio (`Assistant.update_weekly_cap`); sin pantalla |
| RF-05 | El coordinador asigna un turno (laboratorio, día, inicio, fin, un asistente) validando las reglas RN-01 a RN-06. | CU-04 | Programado |
| RF-06 | Un asistente ofrece un turno; otro del mismo laboratorio lo toma; el coordinador aprueba o rechaza; la oferta vence o se retira. | CU-05 | Diseño |
| RF-07 | El asistente marca entrada y salida desde el celular; se registra la hora real. | CU-06 | Programado (API y pantalla) |
| RF-08 | El coordinador consulta por semana los turnos sin asignar y los que terminaron sin cubrirse. | CU-07 | Programado (`MarkUncoveredShiftsUseCase`: un turno que termina sin marca de entrada pasa a `UNCOVERED`, se avisa al coordinador del laboratorio y al de soporte, y la vista semanal lo muestra "sin cubrir") |
| RF-09 | El laboratorio está abierto mientras hay un turno en curso. | CU-07, CU-09 | Programado (`MachineReservationDomainService`) |
| RF-10 | El asistente de turno marca una máquina fuera de servicio; se cancelan sus reservas pendientes y se avisa a los estudiantes. Se registra la reparación. | CU-08 | Programado (API y pantalla) |
| RF-11 | Un estudiante reserva una máquina respetando RN-10 a RN-13. | CU-09 | Programado |
| RF-12 | Una reserva sin llegada en los primeros 15 minutos se libera sola. | CU-10 | Programado |
| RF-13 | El coordinador de soporte ve, por laboratorio y semana, máquinas fuera de servicio y uso de las demás. | CU-11 | Parcial (la vista de soporte muestra el estado actual y las horas reservadas de la semana) |
| RF-14 | El primer día de cada mes se cierra el mes anterior: horas reales por asistente, tarifa por categoría, recargo y horas sobre el tope. | CU-12 | Programado |
| RF-15 | El cierre genera el archivo que acepta Becas. | CU-12 | Programado (CSV) |
| RF-16 | La Coordinación de Soporte fija tarifas por categoría y porcentaje de recargo por vigencia. | CU-13 | Dominio y datos (`TariffPolicy`, tabla `tariff_policies`); sin pantalla |
| RF-17 | Los usuarios entran con su identidad institucional. | CU-14 | Parcial (login de demo con contraseña; directorio real en diseño) |

## 3. Reglas de negocio

| ID | Regla | Referencia en el enunciado |
| :--- | :--- | :--- |
| RN-01 | Un turno tiene exactamente un asistente. No hay turnos sin asistente ni compartidos. | Enunciado — Gestión de turnos |
| RN-02 | Nadie recibe un turno que se traslape con otro suyo, aunque sea en otro laboratorio u otro campus. | Enunciado — Gestión de turnos |
| RN-03 | Nadie supera en ninguna semana el tope de horas que le fijó Becas. | Enunciado — Gestión de turnos |
| RN-04 | No se asigna un bloque fuera de la disponibilidad declarada, salvo que el asistente lo acepte. | Enunciado — Gestión de turnos |
| RN-05 | A un asistente que no está activo no se le asignan turnos. | Enunciado — Reclutamiento y estado de asistentes |
| RN-06 | El coordinador de laboratorio solo modifica el horario de su laboratorio; el de soporte, el de todos. | Enunciado — Gestión de turnos |
| RN-07 | Al aprobar un cambio de turno se vuelve a verificar traslape y tope de quien lo toma. | Enunciado — Cambios de turno |
| RN-08 | Una oferta que nadie tomó vence 24 horas antes de que empiece el turno; quien la hizo puede retirarla mientras nadie la tome. | Enunciado — Cambios de turno |
| RN-09 | Para el pago cuenta lo que el asistente estuvo de verdad (marcas), no lo que decía el horario. | Enunciado — Registro de asistencia |
| RN-10 | Solo se reserva dentro de una franja en la que el laboratorio vaya a estar abierto. | Enunciado — Reservas de equipos |
| RN-11 | Una reserva no pasa de dos horas. | Enunciado — Reservas de equipos |
| RN-12 | Un estudiante tiene como máximo una reserva activa y no acumula más de seis horas reservadas por semana. | Enunciado — Reservas de equipos |
| RN-13 | Si el estudiante no llega en los primeros 15 minutos, la reserva se libera. | Enunciado — Reservas de equipos |
| RN-14 | Una máquina fuera de servicio no se reserva; sus reservas futuras se cancelan y se avisa a los afectados. | Enunciado — Gestión de equipos |
| RN-15 | Las horas de turnos que empiezan a las 18:00 o después, y las de sábado y domingo, se pagan con recargo. | Enunciado — Cálculo de planilla |
| RN-16 | Las horas trabajadas sobre el tope semanal no se pagan; quedan registradas y se avisa al coordinador de soporte. | Enunciado — Cálculo de planilla |
| RN-17 | Un mes cerrado no se recalcula ni se corrige. | Enunciado — Cierre mensual |
| RN-18 | El mes se cierra a partir del primer día del mes siguiente. | Enunciado — Cierre mensual |

## 4. Supuestos

El enunciado deja abiertos algunos puntos. Los resolvimos así y las pruebas reflejan estas decisiones:

| ID | Supuesto |
| :--- | :--- |
| SUP-01 | La semana es la semana ISO (lunes a domingo). Aplica al tope de Becas y a las seis horas de reserva. |
| SUP-02 | Para el recargo cuenta la hora de inicio programada del turno, no la hora de la marca. Si un asistente marca a las 17:45 en un turno de 18:00, todas sus horas reales llevan recargo; si marca a las 18:15 en un turno de 17:00, ninguna lo lleva. |
| SUP-03 | En una semana que cruza de mes, las horas del mes anterior consumen primero el tope; al mes que se cierra le queda el remanente. Solo se pagan las marcas del mes que se cierra. Enero toma en cuenta diciembre del año anterior. |
| SUP-04 | El cierre usa el `weekly_hours_cap` vigente del asistente al momento de ejecutar el cierre. Mantener historial con vigencia por fecha para cambios de tope de Becas se deja como mejora futura, ya que en operación normal los topes cambian por semestre y no a mitad de mes. |
| SUP-05 | Las reservas liberadas por no presentarse y las canceladas no cuentan para las seis horas semanales. Cuentan las activas, las que tienen llegada registrada y las completadas. |
| SUP-06 | Un laboratorio está abierto en una franja si la unión de sus turnos programados (`SCHEDULED`) la cubre sin huecos. Dos turnos seguidos (08:00–12:00 y 12:00–14:00) permiten reservar de 11:00 a 13:00. |
| SUP-07 | Las horas del dominio son hora local de Costa Rica sin zona horaria (`TZ=America/Costa_Rica` en el contenedor). |
| SUP-08 | El archivo para Becas es un CSV con una línea por asistente (`assistant_id`, `assistant_name`, `category`, `regular_hours`, `surcharge_hours`, `unpaid_excess_hours`, `base_rate`, `surcharge_rate`, `total_pay`, `currency`, `period`, `student_id`) y una fila `# TOTAL`. El formato exacto de Becas no se conoce; el adaptador es reemplazable. |
| SUP-09 | Un laboratorio no puede tener dos turnos programados que se traslapen (`OVERLAP_ERROR` y exclusión en BD). Se asume un único asistente responsable por laboratorio en cada franja para garantizar trazabilidad clara de apertura, control de equipos y simplificar el cálculo de cobertura. |
| SUP-10 | Aunque el enunciado indica que «el primer día de cada mes se cierra el mes anterior», el sistema habilita el cierre a partir del día 1 del mes siguiente y exige ejecución explícita con confirmación por parte del coordinador de soporte. Esto evita cierres desatendidos accidentales cuando aún quedan marcas de asistencia abiertas por corregir administrativamente. |

## 5. Requerimientos no funcionales y restricciones

Los atributos de calidad se detallan con escenarios en el [capítulo 03](03-atributos-calidad.md) y las restricciones en el [capítulo 04](04-restricciones-tecnologicas.md).

| ID | Tipo | Enunciado |
| :--- | :--- | :--- |
| QA-01 | Rendimiento | El sistema responde siempre de forma rápida. |
| QA-02 | Disponibilidad | El sistema tiene alta disponibilidad. |
| QA-03 | Picos de carga | Matrícula y finales de semestre no afectan el funcionamiento. |
| QA-04 | Integridad | Las reglas de traslape, topes y mes cerrado se cumplen aunque haya solicitudes simultáneas. |
| QA-05 | Modificabilidad | Las tarifas y el recargo cambian casi cada semestre sin tocar código. |
| QA-06 | Usabilidad | El asistente marca de pie en la puerta, con el celular. |
| QA-07 | Auditabilidad | Las horas no pagadas quedan registradas y el cierre es reproducible. |
| R-01 | Restricción | Despliegue en contenedores Linux de la infraestructura del TEC. |
| R-02 | Restricción | Base de datos PostgreSQL 14. |
| R-03 | Restricción | Solo código abierto; sin nube externa ni licencias. |

## 6. Alcance

### 6.1 Programado

- Dominio y casos de uso de CU-04, CU-09 (con la liberación por no presentarse) y CU-12, con pruebas de contrato por poscondición y extensión, y funciones de aptitud que fallan el build.
- Detección de turnos no cubiertos (parte de CU-07): al terminar un turno sin marca de entrada, pasa a `UNCOVERED`, se avisa a los coordinadores y se cancelan, con aviso, las reservas que quedaron sin asistente.
- API HTTP en Flask, persistencia en PostgreSQL 14 (producción) y SQLite (desarrollo local), migraciones versionadas.
- Pantallas en React para los cuatro roles, incluidas marcas de entrada y salida y la gestión de máquinas fuera de servicio.
- Imagen de contenedor, `docker-compose.yml` con PostgreSQL 14 y pipeline de CI/CD.

### 6.2 Solo diseñado

Reclutamiento (CU-01, CU-02), renuncias y bajas desde una pantalla (CU-03), ofertas de cambio de turno con vencimiento (CU-05), el listado de turnos sin asignar de CU-07, reporte histórico de uso (CU-11), administración de tarifas (CU-13) e integración con el directorio institucional (CU-14).

### 6.3 Fuera de alcance

Según las exclusiones definidas en el enunciado: la asignación de becas y sus requisitos, el pago propiamente dicho (solo se calcula) y el inventario de hardware más allá de qué máquinas hay y si están en servicio.
