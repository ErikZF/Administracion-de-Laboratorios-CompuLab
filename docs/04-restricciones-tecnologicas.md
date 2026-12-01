# 04. Restricciones tecnológicas

La Escuela puso tres condiciones que no podemos negociar (restricciones tecnológicas del enunciado):

| ID | Restricción | Cómo la cumplimos |
| :--- | :--- | :--- |
| R-01 | El sistema se despliega en contenedores Linux de la infraestructura del TEC. | Imagen OCI construida con el `Dockerfile` (base `python:3.12-slim`, Debian). `docker-compose.yml` levanta la aplicación y la base. La imagen corre en cualquier motor compatible (Docker, Podman). |
| R-02 | La base de datos es PostgreSQL 14. | Servicio `db` con `postgres:14-alpine`. El esquema está en `db/migrations/` y usa funciones disponibles en la versión 14 (`btree_gist` como extensión confiable, `EXCLUDE USING gist`, índices parciales, disparadores PL/pgSQL). El CI prueba contra `postgres:14-alpine`. |
| R-03 | Todo es código abierto; no hay presupuesto para nube externa ni licencias. | Todas las dependencias tienen licencia libre (tabla abajo). La aplicación no llama a servicios de terceros en tiempo de ejecución: cero CDN, cero fuentes de Google (solo fuentes del sistema operativo), verificado tanto en `frontend/index.html` como en `frontend/dist/index.html`, y sin analítica. La CSP de producción lo hace cumplir: solo permite el mismo origen (`'self'`), sin hosts externos ni `'unsafe-inline'`; el único script en línea, el del tema, va autorizado por su hash. |

## Pila tecnológica y licencias

| Componente | Versión | Uso | Licencia |
| :--- | :--- | :--- | :--- |
| Python | 3.11 y 3.12 (CI), 3.12 en la imagen | Lenguaje del backend | PSF License |
| Flask (incluye Werkzeug e `itsdangerous`) | 3.1.3 | API HTTP, firma de tokens Bearer y servido del frontend compilado | BSD-3-Clause |
| gunicorn | 27.0.1 | Servidor WSGI de producción | MIT |
| psycopg (con `binary`) | 3.3.9 | Adaptador de PostgreSQL | LGPL-3.0 |
| PostgreSQL | 14 | Base de datos de producción | PostgreSQL License |
| SQLite (módulo `sqlite3` de Python) | la del intérprete | Base local para desarrollo y pruebas | Dominio público |
| React y React DOM | 19 (`^19.0.0`) | Interfaz | MIT |
| Vite y `@vitejs/plugin-react` | 8 (`^8.3.8`) y 6 (`^6.3.0`) | Compilación del frontend | MIT |
| TypeScript | 7 (`^7.0.2`) | Tipado del frontend | Apache-2.0 |
| Node.js | 22 (solo en la etapa de compilación de la imagen) | Compilar el frontend | MIT |
| ruff | 0.17.6 | Análisis estático en CI | MIT |
| Docker Engine y Docker Compose | — | Construir y ejecutar contenedores | Apache-2.0 |

Las versiones de Python están fijadas en `requirements.txt` y `requirements-dev.txt`; las de Node, en `frontend/package-lock.json`. psycopg (LGPL) se usa como biblioteca sin modificarla, que es el uso que esa licencia permite sin obligaciones sobre nuestro código.

## Servicios externos usados solo para construir

| Servicio | Para qué | Por qué no viola R-03 |
| :--- | :--- | :--- |
| GitHub Actions | CI/CD: pruebas, migraciones contra PostgreSQL 14, compilación del frontend, imagen y prueba de humo (`.github/workflows/ci.yml`, `release.yml`). | No ejecuta el sistema; corre las mismas órdenes que se pueden correr a mano con el `Makefile`. Es gratuito para el repositorio. |
| GitHub Container Registry (GHCR) | Guarda las imágenes publicadas (`ghcr.io/<repositorio>`). `release.yml` solo publica después de que CI pasó sobre ese mismo commit. | Solo almacena la imagen. El TEC la descarga a su infraestructura o a un espejo propio. |
| Dependabot | Propone actualizaciones semanales de pip, npm, Actions y Docker. | No interviene en la ejecución. |

El sistema en funcionamiento (aplicación y base de datos) vive solo en la infraestructura del TEC. El job `deploy-instructions` de `release.yml` no se conecta a esa infraestructura ni guarda credenciales: deja escritas las órdenes de despliegue para el operador. Si la Escuela no quisiera depender de GitHub ni siquiera para construir, los pasos del CI se pueden pasar a un servidor propio (por ejemplo, Forgejo o Gitea con su ejecutor de acciones) porque cada paso es una orden de consola.

## Consecuencias en el diseño

- **Dos motores de base de datos.** Usamos PostgreSQL 14 en producción y SQLite para que cualquier integrante pueda correr el sistema y las pruebas sin instalar nada. Ambos implementan los mismos puertos de repositorio; la decisión y sus riesgos están en el ADR-008 ([capítulo 06](06-decisiones-adr.md)).
- **Pruebas sin base de datos.** El enunciado pide probar los contratos con dobles; los usamos (`in_memory_repos.py`, `FakeClock`, `SpyNotificationAdapter`). Las pruebas contra PostgreSQL son aparte y solo corren si existe `COMPULAB_TEST_DATABASE_URL`.
- **Configuración por variables de entorno.** La misma imagen sirve para desarrollo y producción; cambia solo el `.env` ([capítulo 05](05-arquitectura.md), sección 5).
- **Sin recursos de terceros en el navegador.** La fuente es la del sistema operativo (sin Google Fonts ni CDN) y los íconos son SVG en línea propios dentro de los componentes de React.
