from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


API_DIR = Path(__file__).resolve().parents[1]
PROBE = Path(__file__).resolve().parent / "helpers" / "hybrid_fit_rate_limit_probe.py"


def test_hybrid_fit_json_routes_work_with_real_slowapi_headers() -> None:
    env = os.environ.copy()
    env.update(
        {
            "ENVIRONMENT": "development",
            "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
            "SECRET_KEY": "hybrid-fit-rate-limit-test-secret",
            "TURNSTILE_BYPASS": "true",
            "CSRF_PROTECTION_ENABLED": "false",
            "ALLOW_BEARER_TOKENS": "false",
            "EXPOSE_TOKENS_IN_RESPONSE": "false",
        }
    )
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(API_DIR), env.get("PYTHONPATH", "")])
    )
    result = subprocess.run(
        [sys.executable, str(PROBE)],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, (
        "real-limiter hybrid-fit probe failed\n"
        f"stdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )
