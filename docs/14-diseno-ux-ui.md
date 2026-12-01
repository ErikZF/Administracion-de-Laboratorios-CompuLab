# 14. Diseño UX/UI

La interfaz es una SPA en React 19 y TypeScript (`frontend/src/`) que Flask sirve compilada desde `frontend/dist/`. Hay una vista por rol: estudiante, asistente, coordinador de laboratorio y coordinador de soporte. Este capítulo explica las decisiones y las justifica con las heurísticas de Nielsen (N1 a N10) y los criterios de WCAG 2.1 nivel AA.

## 1. Decisiones que aplican a todas las vistas

| Decisión | Por qué | Referencia |
| :--- | :--- | :--- |
| Un solo reloj: la barra superior muestra la "Hora del sistema" que manda el servidor y todas las reglas de la pantalla la usan. | Si la pantalla usara la hora del teléfono, un estudiante podría ver "faltan 2 minutos" mientras el servidor ya liberó su reserva. | N1 visibilidad del estado |
| Las reglas se muestran antes de actuar, como chips cortos: "Máx. 2 h · 1 reserva activa · 6 h por semana · se libera a los 15 min · solo con asistente de turno"; en turnos, "sin traslapes aunque sea otro laboratorio o campus · tope de Becas · solo bloques declarados salvo que acepte · solo activos". | El usuario no tiene que recordar las reglas ni descubrirlas con un error. | N5 prevención de errores, N6 reconocer antes que recordar, N10 ayuda |
| Las opciones inválidas aparecen deshabilitadas con el motivo (por ejemplo, una duración de 2 h 30 min). | Mejor impedir el error que explicarlo después. El servidor valida igual. | N5 |
| Cada código de error del backend (`LAB_CLOSED`, `RESERVATION_LIMIT`, `WEEKLY_CAP_EXCEEDED`...) se traduce a un título y una sugerencia concreta en español e inglés, con `role="alert"`. | "La máquina ya está reservada en esa franja. Elija otra estación u otra hora" sirve; "409 Conflict" no. | N9 ayudar a reconocer y recuperarse de errores; WCAG 3.3.1, 3.3.3 |
| Acciones reversibles con "Deshacer" en el aviso (cancelar una reserva); las irreversibles con diálogo de confirmación. | Control del usuario sin diálogos innecesarios. | N3 control y libertad |
| Español neutro con "usted"; inglés completo. Diccionario tipado con más de 400 claves en cada idioma (EN/ES) y el compilador falla si falta una. | El TEC tiene estudiantes de intercambio; un texto sin traducir rompe la consistencia. | N2 lenguaje del usuario, N4 consistencia; WCAG 3.1.1 |
| Tema claro y oscuro con la misma jerarquía. | Laboratorios con poca luz en la noche y pantallas al sol en el día. | WCAG 1.4.3 en ambos temas |
| Sin recursos de terceros: únicamente fuentes del sistema operativo (cero Google Fonts y cero CDN, tanto en `index.html` como en `dist/index.html`) e íconos SVG propios en línea. | Restricción R-03 y carga más rápida en la red del campus. | — |
| Cada usuario ve solo sus avisos, filtrados en el servidor por el `persona_id` autenticado en `GET /api/state` y persistidos en base de datos (`notifications`, migración `004`). La interfaz reconoce cada aviso por su asunto y lo muestra en el idioma elegido. | Privacidad y consistencia entre reinicios y múltiples workers: un estudiante nunca ve las reservas canceladas de otro. | N4 consistencia |

## 2. Por rol y caso de uso

### 2.1 Estudiante: reservar una máquina (CU-09)

El flujo tiene tres pasos con un resumen fijo a un lado (abajo en móvil):

1. **Laboratorio y horario.** Selector de laboratorio con estado "abierto" o "cerrado" ahora (`Lab Rojo`, `Lab Azul`, `Tierra Media` en Campus Central Cartago B3 y `Laboratorio Computación` en Campus Tecnológico Local San Carlos). Selector de fecha habilitado de lunes a domingo dentro de la franja `07:00–21:00` (consistente con el dominio `Shift`), permitiendo reservar en cualquier día que cuente con cobertura de turnos programados. Barra interactiva de horario del día (en bloques de 30 min, máx. 2 h) que solo habilita franjas cubiertas por turnos programados.
2. **Estación.** El plano del laboratorio (`LabFloorplan.tsx`) muestra cada máquina como disponible, su elección, reservada o fuera de servicio. Cada estado combina color, ícono y nombre accesible, así que no depende del color (WCAG 1.4.1).
3. **Confirmar.** Una lista de verificación en vivo repite las reglas con su estado (cumple o no) antes del botón.

Después de reservar, la tarjeta "Su reserva actual" muestra la cuenta regresiva de los 15 minutos de tolerancia. Cancelar ofrece "Deshacer". El historial dice por qué terminó cada reserva (completada, cancelada por usted, liberada por no llegar, cancelada porque la máquina se dañó).

Heurísticas: N1 (abierto o cerrado, cuenta regresiva), N5 (solo horas válidas), N6 (resumen siempre visible), N8 diseño minimalista (un paso a la vez).

### 2.2 Asistente: en la puerta, con una mano (CU-06, CU-08, CU-10)

- Botón grande de entrada o salida para el turno actual, con la hora del servidor. Si la salida cae en el mismo minuto que la entrada, el mensaje de `ATTENDANCE_TOO_SHORT` dice que espere un minuto.
- "Mis horas" muestra las horas según las marcas reales y cuáles llevan recargo, porque eso es lo que se paga (RN-09).
- Reservas del día con "Confirmar llegada" y un botón "Liberar ausencias (n)" cuando hay reservas vencidas.
- Estaciones: marcar una máquina fuera de servicio abre un diálogo que dice cuántas reservas futuras se van a cancelar y que se avisará a cada estudiante (N1, N5). La sección solo se habilita durante el turno del asistente (desde 15 minutos antes del inicio), que es lo mismo que exige el servidor.
- Si el asistente no está activo, un aviso fijo lo explica y las acciones quedan deshabilitadas.

Objetivos táctiles de 40 a 56 px (WCAG 2.5.5 es AAA; lo tomamos como referencia por el uso de pie).

### 2.3 Coordinador de laboratorio y de soporte: asignar turno (CU-04)

`CoordinatorView.tsx` muestra la semana del laboratorio en un calendario semanal (Weekly Calendar Grid) junto con el planificador para asignar turnos (Assign Shift):

- Los turnos del asistente elegido en otros laboratorios aparecen como bloques "fantasma" en gris. Así el traslape entre laboratorios o campus (CU04-EXT-3) se ve antes de guardar.
- El borrador del turno se pinta verde si cumple todas las reglas y rojo si no.
- Selector de asistente con sus horas de la semana; los inactivos aparecen pero no se pueden elegir (CU04-EXT-2).
- Indicador de horas contra el tope semanal con texto descriptivo.
- Chips con los bloques de disponibilidad declarados. Si el bloque está fuera, aparece una casilla explícita en la que el coordinador confirma que el asistente aceptó cubrir ese horario fuera de su disponibilidad declarada (CU04-POS-3).
- Lista de verificación: permiso, activo, traslape (nombra el turno en conflicto), tope y disponibilidad.
- Aviso cuando el turno empieza a las 18:00 o después o cae en sábado/domingo por recargo (RN-15); los 7 días de la semana (`07:00–21:00`) están habilitados en el calendario semanal y en el formulario, permitiendo programar turnos de fin de semana.
- El coordinador de laboratorio solo ve su laboratorio; el de soporte tiene un selector con los cuatro.
- En móvil, el calendario pasa a una agenda por día.

Heurísticas: N1, N5, N6, N7 (el coordinador de soporte cambia de laboratorio sin salir de la vista).

### 2.4 Coordinador de soporte: cerrar el mes (CU-12)

- Lista de meses con su estado: cerrado, listo para cerrar, con marcas abiertas, en curso o sin marcas. Cada estado dice qué falta (N1, N9).
- Tarjeta con la política tarifaria vigente (`TariffPolicyDTO`: tarifas A y B por hora en colones y porcentaje de recargo).
- Vista previa de pago estimado por asistente y monto total en colones antes de cerrar, replicando las reglas de recargo y tope semanal.
- El botón de cerrar es rojo y abre un diálogo modal de confirmación que advierte que el cierre es definitivo y exige confirmar explícitamente `"Entiendo que el cierre es definitivo"` (N5, N3).
- El resultado aparece como "Definitivo", mostrando el desglose por línea y total en colones (`CRC`), alerta de las horas sobre el tope que se avisaron a soporte, vista previa del CSV en una tabla con `caption` y `scope`, y el botón de descarga para Becas.

## 3. Accesibilidad (WCAG 2.1 AA)

| Criterio | Cómo se cumple |
| :--- | :--- |
| 1.3.1 Información y relaciones | Etiquetas `<label>` en todos los campos; tablas con `caption` y `th scope`; en móvil las tablas pasan a tarjetas apiladas sin perder los encabezados. |
| 1.4.1 Uso del color | Estados de máquina y de reglas con ícono y texto además del color. |
| 1.4.3 Contraste mínimo | Texto con contraste de 4,5:1 o más en tema claro y oscuro. |
| 2.1.1 Teclado | Todo se opera con teclado; las pestañas (`role="tablist"`) siguen el patrón WAI-ARIA con `ArrowLeft`, `ArrowRight`, `Home` y `End`; los diálogos cierran con Escape. |
| 2.4.1 Saltar bloques | Enlace "Saltar al contenido principal" al inicio (`App.tsx`). |
| 2.4.2 Título de página | `document.title` cambia con la vista (`<vista> · CompuLab`). |
| 2.4.7 Foco visible | Contorno de 3 px con `:focus-visible` en todos los controles. |
| 3.3.1 y 3.3.3 Errores | Mensaje que identifica el error y sugiere cómo corregirlo, anunciado con `role="alert"`. |
| 4.1.2 Nombre, función, valor | Roles ARIA en pestañas y regiones; nombres accesibles en las estaciones del plano. |
| 4.1.3 Mensajes de estado | Avisos en regiones `aria-live` (`polite` para confirmaciones, `assertive` para errores) en `ToastRegion.tsx`. |
| 2.3.3 (referencia) | `prefers-reduced-motion` desactiva las transiciones no esenciales. |

## 4. Verificación

- Capturas reales a 1440 px y 390 px de ancho, en tema claro y oscuro y en español e inglés, para las cinco vistas.
- Recorridos completos de los tres casos de uso y del asistente en la puerta sin errores en la consola del navegador.
- Recorrido solo con teclado en las cinco vistas.
- Revisión de contraste de textos, bordes de controles y estados en ambos temas.
- Tamaño del bundle compilado con Vite: `113.77 kB` de JavaScript (~114 KB) y `23.89 kB` de CSS (~24 KB) comprimidos con gzip.

No hicimos pruebas con usuarios reales ni con lector de pantalla completo; quedan como trabajo pendiente.

## 5. Estructura del frontend

| Archivo | Responsabilidad |
| :--- | :--- |
| `App.tsx` | Sesión, rol, tema, idioma y consulta periódica de `GET /api/state`. |
| `components/Topbar.tsx` | Hora del sistema, idioma, tema, avisos, sesión. |
| `components/ToastRegion.tsx` | Avisos en regiones vivas, con "Deshacer". |
| `components/Modals.tsx` | Diálogos nativos, incluido el de acción irreversible. |
| `components/LabFloorplan.tsx` | Plano de cada laboratorio con estados accesibles. |
| `views/LoginView.tsx`, `StudentView.tsx`, `AssistantView.tsx`, `CoordinatorView.tsx`, `SupportView.tsx` | Una vista por rol; `CoordinatorView.tsx` incluye el calendario semanal y la asignación de turnos (CU-04). |
| `i18n/` | Diccionario ES/EN tipado y contexto de idioma. |
| `utils/format.ts` | Utilidades de formato para fechas, horas y moneda. |
