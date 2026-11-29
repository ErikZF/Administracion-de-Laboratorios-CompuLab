"""Unit tests for AST-based architectural fitness functions (FF-01, FF-02, FF-03)."""

from pathlib import Path
import tempfile
import unittest

from compulab.fitness.checks import (
    FitnessViolationError,
    check_domain_encapsulation,
    check_domain_purity,
    check_layer_dependencies,
    run_all_fitness_checks,
)


class FitnessChecksTests(unittest.TestCase):
    """Dedicated verification and violation-injection tests for each fitness function."""

    def test_real_codebase_passes_all_fitness_checks(self) -> None:
        compulab_root = Path(__file__).resolve().parent.parent / "src" / "compulab"
        run_all_fitness_checks(compulab_root)

    def test_ff01_detects_layer_dependency_violation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "compulab"
            (root / "domain").mkdir(parents=True)
            (root / "application").mkdir(parents=True)

            (root / "domain" / "bad_domain.py").write_text(
                "from compulab.infrastructure import fake_clock\n",
                encoding="utf-8",
            )
            (root / "application" / "bad_app.py").write_text(
                "from compulab.web import server\n",
                encoding="utf-8",
            )

            violations = check_layer_dependencies(root)
            self.assertEqual(len(violations), 2)
            self.assertTrue(any("domain" in v and "infrastructure" in v for v in violations))
            self.assertTrue(any("application" in v and "web" in v for v in violations))

            with self.assertRaises(FitnessViolationError):
                run_all_fitness_checks(root)

    def test_ff02_detects_domain_purity_violation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "compulab"
            (root / "domain").mkdir(parents=True)

            (root / "domain" / "impure.py").write_text(
                "import os\n"
                "from datetime import datetime\n"
                "def impure_fn():\n"
                "    now = datetime.now()\n"
                "    f = open('data.txt', 'r')\n"
                "    return os.getcwd(), now, f\n",
                encoding="utf-8",
            )

            violations = check_domain_purity(root)
            self.assertEqual(len(violations), 3)
            self.assertTrue(any("forbidden I/O import 'os'" in v for v in violations))
            self.assertTrue(any("datetime.now" in v for v in violations))
            self.assertTrue(any("open(...)" in v for v in violations))

            with self.assertRaises(FitnessViolationError):
                run_all_fitness_checks(root)

    def test_ff03_detects_public_attribute_encapsulation_violation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "compulab"
            (root / "domain").mkdir(parents=True)

            (root / "domain" / "entities.py").write_text(
                "class UnencapsulatedEntity:\n"
                "    def __init__(self) -> None:\n"
                "        self.hours = 5\n",
                encoding="utf-8",
            )

            violations = check_domain_encapsulation(root)
            self.assertEqual(len(violations), 1)
            self.assertIn("self.hours", violations[0])

            with self.assertRaises(FitnessViolationError):
                run_all_fitness_checks(root)
