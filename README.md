# CompuLab: laboratorios de la Escuela de Computación

## Requisitos

- Python **3.11** o superior.

## Instalación

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Windows

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Pruebas y funciones de aptitud

### Linux / macOS

```bash
PYTHONPATH=src python scripts/check.py
```

### Windows

```powershell
python scripts\check.py
```

## Servidor local (SQLite)

### Linux / macOS

```bash
PYTHONPATH=src python -m compulab.web.server
```

### Windows (PowerShell)

```powershell
$env:PYTHONPATH = "src"
python -m compulab.web.server
```

### Windows (CMD)

```bat
set PYTHONPATH=src && python -m compulab.web.server
```

Luego abrir en el navegador: http://127.0.0.1:8000

## Con contenedores y PostgreSQL 14

1. Copiar `.env.example` a `.env` y definir `POSTGRES_PASSWORD`:

```bash
cp .env.example .env
```

2. Levantar los servicios:

```bash
docker compose up -d --build
```

## Documentación

- Documento de diseño: [docs/DOCUMENTO_DISENO.md](docs/DOCUMENTO_DISENO.md)
