"""AST-based architectural fitness functions (FF-01, FF-02, FF-03, FF-04)."""

import ast
from pathlib import Path

ALLOWED_DOMAIN_STDLIB = frozenset(
    {
        "__future__",
        "abc",
        "collections",
        "contextlib",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "functools",
        "itertools",
        "math",
        "operator",
        "re",
        "typing",
    }
)

FORBIDDEN_APPLICATION_MODULES = frozenset(
    {
        "flask",
        "werkzeug",
        "psycopg",
        "psycopg2",
        "sqlite3",
        "sqlalchemy",
        "django",
        "fastapi",
        "importlib",
    }
)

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
        "tempfile",
        "shutil",
        "glob",
        "logging",
        "importlib",
        "ctypes",
        "multiprocessing",
        "threading",
    }
)

FORBIDDEN_DATETIME_METHODS = frozenset({"now", "utcnow", "today"})
FORBIDDEN_DATE_METHODS = frozenset({"today"})
FORBIDDEN_TIME_FUNCTIONS = frozenset(
    {"time", "monotonic", "perf_counter", "process_time", "thread_time"}
)

FORBIDDEN_CLOCK_CALLS = frozenset(
    {
        ("datetime", "now"),
        ("datetime", "utcnow"),
        ("datetime", "today"),
        ("date", "today"),
        ("time", "time"),
        ("time", "monotonic"),
        ("time", "perf_counter"),
        ("time", "process_time"),
        ("time", "thread_time"),
    }
)

ENUM_BASE_NAMES = frozenset({"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"})
FORBIDDEN_WEB_REPO_METHODS = frozenset({"save", "insert", "delete"})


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


def _collect_import_aliases(tree: ast.AST) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    """Map local names to imported module names or (module, symbol) pairs."""
    module_aliases: dict[str, str] = {}
    symbol_aliases: dict[str, tuple[str, str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                module_aliases[local] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                symbol_aliases[local] = (node.module, alias.name)
    return module_aliases, symbol_aliases


def check_layer_dependencies(compulab_root: Path) -> list[str]:
    """FF-01: Enforce inward-only Clean Architecture layer dependencies and domain whitelist."""
    violations: list[str] = []

    # 1. Domain: strict whitelist (only compulab.domain.* and pure stdlib)
    for py_file in _iter_python_files(compulab_root / "domain"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        module_aliases, symbol_aliases = _collect_import_aliases(tree)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for target in _resolve_import_targets(py_file, compulab_root, node):
                    top = target.split(".")[0]
                    is_domain = target == "compulab.domain" or target.startswith("compulab.domain.")
                    if not is_domain and top not in ALLOWED_DOMAIN_STDLIB:
                        violations.append(
                            f"FF-01 {py_file}:{node.lineno}: 'domain' cannot import '{target}' "
                            "(outside domain/pure-stdlib whitelist)."
                        )
            elif isinstance(node, ast.Call):
                violations.extend(
                    _check_dynamic_import_call(
                        py_file, "domain", node, module_aliases, symbol_aliases
                    )
                )

    # 2. Application: forbid infrastructure, web, fitness, third-party web/db frameworks, dynamic imports
    app_forbidden_layers = ("infrastructure", "web", "fitness")
    for py_file in _iter_python_files(compulab_root / "application"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        module_aliases, symbol_aliases = _collect_import_aliases(tree)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for target in _resolve_import_targets(py_file, compulab_root, node):
                    parts = target.split(".")
                    if len(parts) >= 2 and parts[0] == "compulab" and parts[1] in app_forbidden_layers:
                        violations.append(
                            f"FF-01 {py_file}:{node.lineno}: 'application' cannot import '{target}'."
                        )
                    elif parts[0] in app_forbidden_layers or parts[0] in FORBIDDEN_APPLICATION_MODULES:
                        violations.append(
                            f"FF-01 {py_file}:{node.lineno}: 'application' cannot import '{target}'."
                        )
            elif isinstance(node, ast.Call):
                violations.extend(
                    _check_dynamic_import_call(
                        py_file, "application", node, module_aliases, symbol_aliases
                    )
                )

    # 3. Infrastructure: forbid web
    for py_file in _iter_python_files(compulab_root / "infrastructure"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            for target in _resolve_import_targets(py_file, compulab_root, node):
                parts = target.split(".")
                if (len(parts) >= 2 and parts[0] == "compulab" and parts[1] == "web") or parts[0] == "web":
                    violations.append(
                        f"FF-01 {py_file}:{node.lineno}: 'infrastructure' cannot import '{target}'."
                    )

    return violations


def _check_dynamic_import_call(
    py_file: Path,
    layer: str,
    node: ast.Call,
    module_aliases: dict[str, str],
    symbol_aliases: dict[str, tuple[str, str]],
) -> list[str]:
    violations: list[str] = []
    if isinstance(node.func, ast.Name):
        if node.func.id == "__import__":
            violations.append(
                f"FF-01 {py_file}:{node.lineno}: forbidden dynamic import '__import__(...)' in '{layer}'."
            )
        elif node.func.id in symbol_aliases:
            mod, sym = symbol_aliases[node.func.id]
            if mod == "importlib" and sym == "import_module":
                violations.append(
                    f"FF-01 {py_file}:{node.lineno}: forbidden dynamic import "
                    f"'{node.func.id}(...)' (importlib.import_module) in '{layer}'."
                )
    elif isinstance(node.func, ast.Attribute) and node.func.attr == "import_module":
        owner = _attribute_owner_name(node.func.value)
        resolved = module_aliases.get(owner, owner) if owner is not None else None
        if resolved == "importlib":
            violations.append(
                f"FF-01 {py_file}:{node.lineno}: forbidden dynamic import "
                f"'importlib.import_module(...)' in '{layer}'."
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
            module_aliases, symbol_aliases = _collect_import_aliases(tree)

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
                    if isinstance(node.func, ast.Name):
                        if node.func.id == "open":
                            violations.append(
                                f"FF-02 {py_file}:{node.lineno}: forbidden call 'open(...)' in '{layer}'."
                            )
                        elif node.func.id in symbol_aliases:
                            mod, sym = symbol_aliases[node.func.id]
                            top_mod = mod.split(".")[0]
                            if top_mod == "time" and sym in FORBIDDEN_TIME_FUNCTIONS:
                                violations.append(
                                    f"FF-02 {py_file}:{node.lineno}: forbidden clock call "
                                    f"'{node.func.id}(...)' (time.{sym}) in '{layer}'."
                                )
                            elif top_mod == "tempfile":
                                violations.append(
                                    f"FF-02 {py_file}:{node.lineno}: forbidden I/O call "
                                    f"'{node.func.id}(...)' (tempfile.{sym}) in '{layer}'."
                                )
                    elif isinstance(node.func, ast.Attribute):
                        attr = node.func.attr
                        if isinstance(node.func.value, ast.Name):
                            local_name = node.func.value.id
                            if local_name in symbol_aliases:
                                mod, sym = symbol_aliases[local_name]
                                if mod == "datetime" and sym == "datetime" and attr in FORBIDDEN_DATETIME_METHODS:
                                    violations.append(
                                        f"FF-02 {py_file}:{node.lineno}: forbidden clock call "
                                        f"'{local_name}.{attr}(...)' (datetime.{attr}) in '{layer}'."
                                    )
                                    continue
                                if mod == "datetime" and sym == "date" and attr in FORBIDDEN_DATE_METHODS:
                                    violations.append(
                                        f"FF-02 {py_file}:{node.lineno}: forbidden clock call "
                                        f"'{local_name}.{attr}(...)' (date.{attr}) in '{layer}'."
                                    )
                                    continue
                            resolved_mod = module_aliases.get(local_name, local_name).split(".")[0]
                            if (resolved_mod, attr) in FORBIDDEN_CLOCK_CALLS:
                                violations.append(
                                    f"FF-02 {py_file}:{node.lineno}: forbidden clock call "
                                    f"'{local_name}.{attr}(...)' in '{layer}'."
                                )
                                continue
                            if resolved_mod == "tempfile":
                                violations.append(
                                    f"FF-02 {py_file}:{node.lineno}: forbidden I/O call "
                                    f"'{local_name}.{attr}(...)' (tempfile.{attr}) in '{layer}'."
                                )
                                continue
                        elif isinstance(node.func.value, ast.Attribute):
                            owner = _attribute_owner_name(node.func.value)
                            if owner is not None and (owner, attr) in FORBIDDEN_CLOCK_CALLS:
                                violations.append(
                                    f"FF-02 {py_file}:{node.lineno}: forbidden clock call "
                                    f"'{owner}.{attr}(...)' in '{layer}'."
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
    """FF-03: Ensure all domain modules only assign private self._* attributes and never use setattr."""
    violations: list[str] = []

    for py_file in _iter_python_files(compulab_root / "domain"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "setattr":
                violations.append(
                    f"FF-03 {py_file}:{node.lineno}: forbidden 'setattr(...)' call in domain."
                )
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


def check_web_uses_use_cases(compulab_root: Path) -> list[str]:
    """FF-04: Ensure web/routes.py delegates writes to use cases instead of calling *_repo.save/insert/delete."""
    violations: list[str] = []
    routes_file = compulab_root / "web" / "routes.py"
    if not routes_file.exists():
        return violations

    tree = ast.parse(routes_file.read_text(encoding="utf-8"), filename=str(routes_file))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr not in FORBIDDEN_WEB_REPO_METHODS:
            continue
        owner = _attribute_owner_name(node.func.value)
        if owner is not None and owner.endswith("_repo"):
            violations.append(
                f"FF-04 {routes_file}:{node.lineno}: web route directly calls "
                f"'{owner}.{node.func.attr}(...)'; delegate to an application use case."
            )
    return violations


def run_all_fitness_checks(compulab_root: Path) -> None:
    """Execute all architectural fitness checks and raise FitnessViolationError on any failure."""
    violations: list[str] = []
    violations.extend(check_layer_dependencies(compulab_root))
    violations.extend(check_domain_purity(compulab_root))
    violations.extend(check_domain_encapsulation(compulab_root))
    violations.extend(check_web_uses_use_cases(compulab_root))

    if violations:
        raise FitnessViolationError(
            "Architectural fitness violations detected:\n" + "\n".join(violations)
        )
