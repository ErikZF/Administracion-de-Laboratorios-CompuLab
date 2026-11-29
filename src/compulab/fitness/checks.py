"""AST-based architectural fitness functions (FF-01, FF-02, FF-03)."""

import ast
from pathlib import Path

FORBIDDEN_IO_MODULES = frozenset(
    {
        "os",
        "sys",
        "pathlib",
        "io",
        "socket",
        "urllib",
        "http",
        "subprocess",
        "sqlite3",
        "psycopg",
        "psycopg2",
        "requests",
    }
)

FORBIDDEN_CLOCK_CALLS = frozenset(
    {
        ("datetime", "now"),
        ("datetime", "utcnow"),
        ("date", "today"),
        ("time", "time"),
    }
)

ENUM_BASE_NAMES = frozenset({"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"})


class FitnessViolationError(Exception):
    """Raised when one or more architectural fitness checks fail."""


def _iter_python_files(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    return sorted(p for p in directory.rglob("*.py") if p.is_file())


def _resolve_import_targets(
    py_file: Path, compulab_root: Path, node: ast.Import | ast.ImportFrom
) -> list[str]:
    """Resolve imported module dotted names relative to compulab package."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]

    if node.level == 0:
        return [node.module] if node.module else []

    rel = py_file.relative_to(compulab_root)
    package_parts = ["compulab", *rel.parts[:-1]]
    up = node.level - 1
    if up >= len(package_parts):
        base_parts: list[str] = []
    else:
        base_parts = package_parts[: len(package_parts) - up]

    if node.module:
        return [".".join([*base_parts, node.module])]
    return [".".join([*base_parts, alias.name]) for alias in node.names]


def check_layer_dependencies(compulab_root: Path) -> list[str]:
    """FF-01: Enforce inward-only Clean Architecture layer dependencies."""
    violations: list[str] = []
    rules: list[tuple[str, tuple[str, ...]]] = [
        ("domain", ("application", "infrastructure", "fitness", "web")),
        ("application", ("infrastructure", "web")),
    ]

    for layer, forbidden_layers in rules:
        layer_dir = compulab_root / layer
        for py_file in _iter_python_files(layer_dir):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.Import, ast.ImportFrom)):
                    continue
                for target in _resolve_import_targets(py_file, compulab_root, node):
                    parts = target.split(".")
                    if len(parts) >= 2 and parts[0] == "compulab" and parts[1] in forbidden_layers:
                        violations.append(
                            f"FF-01 {py_file}:{node.lineno}: '{layer}' cannot import '{target}'."
                        )
                    elif parts[0] in forbidden_layers:
                        violations.append(
                            f"FF-01 {py_file}:{node.lineno}: '{layer}' cannot import '{target}'."
                        )
    return violations


def _attribute_owner_name(expr: ast.expr) -> str | None:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return expr.attr
    return None


def check_domain_purity(compulab_root: Path) -> list[str]:
    """FF-02: Ensure domain and application layers are free of I/O and wall-clock calls."""
    violations: list[str] = []

    for layer in ("domain", "application"):
        for py_file in _iter_python_files(compulab_root / layer):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top_module = alias.name.split(".")[0]
                        if top_module in FORBIDDEN_IO_MODULES:
                            violations.append(
                                f"FF-02 {py_file}:{node.lineno}: forbidden I/O import '{alias.name}' in '{layer}'."
                            )
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        top_module = node.module.split(".")[0]
                        if top_module in FORBIDDEN_IO_MODULES:
                            violations.append(
                                f"FF-02 {py_file}:{node.lineno}: forbidden I/O import '{node.module}' in '{layer}'."
                            )
                elif isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id == "open":
                        violations.append(
                            f"FF-02 {py_file}:{node.lineno}: forbidden call 'open(...)' in '{layer}'."
                        )
                    elif isinstance(node.func, ast.Attribute):
                        owner = _attribute_owner_name(node.func.value)
                        if owner is not None and (owner, node.func.attr) in FORBIDDEN_CLOCK_CALLS:
                            violations.append(
                                f"FF-02 {py_file}:{node.lineno}: forbidden clock call "
                                f"'{owner}.{node.func.attr}(...)' in '{layer}'."
                            )
    return violations


def _is_enum_class(class_node: ast.ClassDef) -> bool:
    for base in class_node.bases:
        if isinstance(base, ast.Name) and base.id in ENUM_BASE_NAMES:
            return True
        if isinstance(base, ast.Attribute) and base.attr in ENUM_BASE_NAMES:
            return True
    return False


def _extract_self_attr_targets(target: ast.expr) -> list[str]:
    if isinstance(target, ast.Attribute):
        if isinstance(target.value, ast.Name) and target.value.id == "self":
            return [target.attr]
        return []
    if isinstance(target, (ast.Tuple, ast.List)):
        attrs: list[str] = []
        for elt in target.elts:
            attrs.extend(_extract_self_attr_targets(elt))
        return attrs
    return []


def _walk_class_without_nested(class_node: ast.ClassDef) -> list[ast.AST]:
    nodes: list[ast.AST] = []
    stack: list[ast.AST] = list(class_node.body)
    while stack:
        current = stack.pop()
        if isinstance(current, ast.ClassDef):
            continue
        nodes.append(current)
        stack.extend(ast.iter_child_nodes(current))
    return nodes


def check_domain_encapsulation(compulab_root: Path) -> list[str]:
    """FF-03: Ensure domain entities and value objects only assign private self._* attributes."""
    violations: list[str] = []
    target_files = [
        compulab_root / "domain" / "entities.py",
        compulab_root / "domain" / "value_objects.py",
    ]

    for py_file in target_files:
        if not py_file.exists():
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if _is_enum_class(node):
                continue

            for stmt in _walk_class_without_nested(node):
                assigned_attrs: list[str] = []
                if isinstance(stmt, ast.Assign):
                    for tgt in stmt.targets:
                        assigned_attrs.extend(_extract_self_attr_targets(tgt))
                elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
                    assigned_attrs.extend(_extract_self_attr_targets(stmt.target))

                for attr_name in assigned_attrs:
                    if not attr_name.startswith("_"):
                        lineno = getattr(stmt, "lineno", node.lineno)
                        violations.append(
                            f"FF-03 {py_file}:{lineno}: class '{node.name}' assigns public "
                            f"attribute 'self.{attr_name}'."
                        )
    return violations


def run_all_fitness_checks(compulab_root: Path) -> None:
    """Execute all architectural fitness checks and raise FitnessViolationError on any failure."""
    violations: list[str] = []
    violations.extend(check_layer_dependencies(compulab_root))
    violations.extend(check_domain_purity(compulab_root))
    violations.extend(check_domain_encapsulation(compulab_root))

    if violations:
        raise FitnessViolationError(
            "Architectural fitness violations detected:\n" + "\n".join(violations)
        )
