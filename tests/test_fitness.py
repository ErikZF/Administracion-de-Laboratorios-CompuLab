"""Unit tests for AST-based architectural fitness functions (FF-01, FF-02, FF-03, FF-04)."""

from pathlib import Path
import tempfile
import unittest

from compulab.fitness.checks import (
    FitnessViolationError,
    check_domain_encapsulation,
    check_domain_purity,
    check_layer_dependencies,
    check_web_uses_use_cases,
    run_all_fitness_checks,
)


class FitnessChecksTests(unittest.TestCase):
    """Dedicated verification and violation-injection tests for each fitness function."""

    def test_real_codebase_passes_all_fitness_checks(self) -> None:
        compulab_root = Path(__file__).resolve().parent.parent / "src" / "compulab"
        run_all_fitness_checks(compulab_root)

    def test_ff01_detects_layer_dependency_and_whitelist_violations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "compulab"
            (root / "domain").mkdir(parents=True)
            (root / "application").mkdir(parents=True)
            (root / "infrastructure").mkdir(parents=True)

            # 1. Domain importing infrastructure + third-party flask + dynamic imports
            (root / "domain" / "services.py").write_text(
                "import flask\n"
                "import importlib\n"
                "from compulab.infrastructure import fake_clock\n"
                "def bad():\n"
                "    importlib.import_module('compulab.web.routes')\n"
                "    return __import__('os')\n",
                encoding="utf-8",
            )
            # 2. Application importing web
            (root / "application" / "bad_app.py").write_text(
                "from compulab.web import server\n",
                encoding="utf-8",
            )
            # 3. Infrastructure importing web
            (root / "infrastructure" / "bad_infra.py").write_text(
                "from compulab.web import routes\n",
                encoding="utf-8",
            )

            violations = check_layer_dependencies(root)
            self.assertTrue(any("flask" in v for v in violations))
            self.assertTrue(any("importlib.import_module" in v for v in violations))
            self.assertTrue(any("__import__" in v for v in violations))
            self.assertTrue(any("domain" in v and "infrastructure" in v for v in violations))
            self.assertTrue(any("application" in v and "web" in v for v in violations))
            self.assertTrue(any("infrastructure" in v and "web" in v for v in violations))

            with self.assertRaises(FitnessViolationError):
                run_all_fitness_checks(root)

    def test_ff02_detects_domain_purity_and_alias_violations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "compulab"
            (root / "domain").mkdir(parents=True)
            (root / "application").mkdir(parents=True)

            (root / "domain" / "impure.py").write_text(
                "import os\n"
                "from datetime import datetime as _dt, datetime\n"
                "def impure_fn():\n"
                "    a = _dt.now()\n"
                "    b = datetime.today()\n"
                "    f = open('data.txt', 'r')\n"
                "    return os.getcwd(), a, b, f\n",
                encoding="utf-8",
            )
            (root / "application" / "impure_app.py").write_text(
                "from time import time as _t\n"
                "import tempfile\n"
                "def bad_app():\n"
                "    return _t(), tempfile.mkstemp()\n",
                encoding="utf-8",
            )

            violations = check_domain_purity(root)
            self.assertTrue(any("forbidden I/O import 'os'" in v for v in violations))
            self.assertTrue(any("_dt.now" in v for v in violations))
            self.assertTrue(any("datetime.today" in v for v in violations))
            self.assertTrue(any("open(...)" in v for v in violations))
            self.assertTrue(any("_t(...)" in v and "time.time" in v for v in violations))
            self.assertTrue(any("tempfile" in v for v in violations))

            with self.assertRaises(FitnessViolationError):
                run_all_fitness_checks(root)

    def test_ff03_detects_public_attribute_and_setattr_across_all_domain_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "compulab"
            (root / "domain").mkdir(parents=True)

            (root / "domain" / "services.py").write_text(
                "class UnencapsulatedService:\n"
                "    def __init__(self) -> None:\n"
                "        self.hours = 5\n"
                "        setattr(self, 'hours', 5)\n",
                encoding="utf-8",
            )

            violations = check_domain_encapsulation(root)
            self.assertEqual(len(violations), 2)
            self.assertTrue(any("self.hours" in v for v in violations))
            self.assertTrue(any("setattr" in v for v in violations))

            with self.assertRaises(FitnessViolationError):
                run_all_fitness_checks(root)

    def test_ff04_detects_direct_repo_writes_in_web_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "compulab"
            (root / "web").mkdir(parents=True)

            (root / "web" / "routes.py").write_text(
                "def bad_route(c, reservation):\n"
                "    c.reservation_repo.save(reservation)\n"
                "    reservation_repo.insert(reservation)\n"
                "    reservation_repo.delete('R1')\n",
                encoding="utf-8",
            )

            violations = check_web_uses_use_cases(root)
            self.assertEqual(len(violations), 3)
            self.assertTrue(any("reservation_repo.save" in v for v in violations))
            self.assertTrue(any("reservation_repo.insert" in v for v in violations))
            self.assertTrue(any("reservation_repo.delete" in v for v in violations))

            with self.assertRaises(FitnessViolationError):
                run_all_fitness_checks(root)
