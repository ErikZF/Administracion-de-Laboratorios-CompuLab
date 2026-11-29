"""CompuLab - Sistema de Gestión de Laboratorios de Cómputo."""

# Single source of truth for the application version. It is exposed by
# GET /api/health, stamped as an OCI label on the container image and checked
# against release tags in CI.
__version__ = "1.0.0"
