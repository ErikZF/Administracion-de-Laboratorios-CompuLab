# CompuLab: laboratorios de la Escuela de Computación

## Cómo instalar y cómo correr las pruebas

Requiere Python **3.11+**. En Windows, active el entorno con `.venv\Scripts\activate`.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/check.py
```

## Servidor local (SQLite)

Para iniciar con datos de demostración y reloj simulado (turnos, reservas y planilla listos para probar):

```bash
PYTHONPATH=src python -m compulab.web.server --demo-clock
```

En Windows (PowerShell): `$env:PYTHONPATH = "src"; python -m compulab.web.server --demo-clock`. Luego abrir `http://127.0.0.1:8000`.

Si se omite `--demo-clock`, el servidor corre con el reloj real del sistema y horarios de la semana vacíos listos para programar mediante CU-04 (para poblar turnos automáticos en reloj real, defina `COMPULAB_DEMO_STAFF=true`).

## Con contenedores y PostgreSQL 14

```bash
cp .env.example .env   # definir POSTGRES_PASSWORD
docker compose up -d --build
```

## Documentación

- Documento de diseño: [docs/DOCUMENTO_DISENO.md](docs/DOCUMENTO_DISENO.md)
