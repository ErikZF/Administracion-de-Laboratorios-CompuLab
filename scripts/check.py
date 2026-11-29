"""Verification runner: executes architectural fitness functions and unit tests."""

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    src_dir = repo_root / "src"
    compulab_root = src_dir / "compulab"

    sys.path.insert(0, str(src_dir))
    from compulab.fitness.checks import FitnessViolationError, run_all_fitness_checks

    print("Running architectural fitness checks...")
    try:
        run_all_fitness_checks(compulab_root)
    except FitnessViolationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("All fitness checks passed.")

    print("Running unit test suite...")
    env = dict(os.environ)
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_pythonpath}" if existing_pythonpath else str(src_dir)

    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=str(repo_root),
        env=env,
        check=False,
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
