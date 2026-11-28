import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    lint_paths = ["beaverhabits", "tests", "migrations", "scripts"]
    lint = subprocess.run(
        [sys.executable, "-m", "ruff", "check", *lint_paths],
        cwd=root,
    )
    if lint.returncode:
        return lint.returncode

    test_env = {
        **os.environ,
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "HABITS_STORAGE": "USER_DISK",
    }
    return subprocess.run(
        [sys.executable, "-m", "pytest"], cwd=root, env=test_env
    ).returncode


if __name__ == "__main__":
    sys.exit(main())
