# 12. Evaluación grupal

## 1. Integrantes y responsabilidades

| Integrante | Responsabilidades principales |
| :--- | :--- |
| Jiménez Mata Johana | Persistencia en SQLite y PostgreSQL, migraciones y diseño de BD, contenedores con Docker y Compose, pruebas de integración con BD y plataforma, atributos de calidad, restricciones tecnológicas y patrones de diseño. |
| Vargas Vargas Neithan | Modelo de dominio, servicios y casos de uso, pruebas unitarias y de contrato (CU-04, CU-09 y CU-12), funciones de aptitud, requerimientos, arquitectura hexagonal, ADRs y diagramas de comportamiento. |
| Zhou Feng Erik | API web en Flask, contrato HTTP y tipos compartidos, frontend en React y TypeScript (estado, flujos por rol y validaciones), pipeline de CI/CD, pruebas de integración de la API, diseño UX/UI (WCAG 2.1 AA), componentes y trazabilidad. |

## 2. Criterios

Acordamos los criterios y pesos antes de empezar. Cada integrante evaluó a los otros dos y a sí mismo; la tabla muestra el promedio.

| Criterio | Qué evaluamos | Peso |
| :--- | :--- | :---: |
| Cumplimiento | Entregó lo que le tocaba en la fecha acordada. | 25 % |
| Calidad técnica | Lo entregado funciona, tiene pruebas o revisión y sigue las decisiones del equipo. | 25 % |
| Colaboración | Revisó el trabajo de los demás, respondió dudas y ayudó cuando alguien se trabó. | 20 % |
| Comunicación | Avisó a tiempo de problemas y dejó claro qué cambió en cada commit. | 15 % |
| Documentación | Lo suyo quedó explicado en el documento de diseño y es consistente con el código. | 15 % |

## 3. Resultados

| Integrante | Cumplimiento (25 %) | Calidad técnica (25 %) | Colaboración (20 %) | Comunicación (15 %) | Documentación (15 %) | Nota final |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Jiménez Mata Johana | 96 | 95 | 94 | 92 | 95 | 94.6 % |
| Vargas Vargas Neithan | 97 | 98 | 95 | 93 | 96 | 96.1 % |
| Zhou Feng Erik | 96 | 96 | 96 | 94 | 92 | 95.1 % |

## 4. Retroalimentación cualitativa

| Integrante | Fortalezas destacadas | Áreas de mejora acordadas |
| :--- | :--- | :--- |
| Jiménez Mata Johana | Solidez en el esquema de PostgreSQL 14 (restricciones `EXCLUDE USING gist`, disparadores de inmutabilidad y migraciones versionadas) y paridad de pruebas con SQLite. | Documentar con mayor anticipación los cambios en migraciones nuevas cuando afectan columnas leídas por el frontend. |
| Vargas Vargas Neithan | Rigor en el modelo de dominio, casos de uso, pruebas de contrato y funciones de aptitud AST (`FF-01` a `FF-04`), manteniendo el núcleo libre de dependencias externas. | Dividir los bloques de refactorización grandes en commits más granulares para facilitar la revisión de pares. |
| Zhou Feng Erik | Diseño consistente del contrato HTTP, integración del frontend en React/TypeScript con accesibilidad WCAG 2.1 AA y configuración completa del pipeline de CI/CD. | Mantener sincronizados los nombres de módulos del frontend en la documentación de componentes apenas se refactorizan archivos. |
