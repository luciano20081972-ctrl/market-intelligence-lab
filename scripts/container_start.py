from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

from packages.auth.tailnet import API_SOCKET, OWNER_MODE
from packages.core.config import get_settings
from packages.database.session import create_database_engine


def main() -> None:
    settings = get_settings()
    settings.ensure_runtime_directories()
    if settings.auth_mode == OWNER_MODE:
        socket_dir = Path(API_SOCKET).parent
        stat = socket_dir.stat()
        if stat.st_uid != os.getuid() or stat.st_mode & 0o777 != 0o700:
            raise RuntimeError("Owner API socket directory must be private and runtime-owned")
        engine = create_database_engine(settings.database_url)
        try:
            with engine.connect() as connection:
                revisions = list(
                    connection.scalars(
                        text("SELECT version_num FROM alembic_version ORDER BY version_num")
                    )
                )
            if revisions != [settings.expected_schema_revision]:
                raise RuntimeError("Owner API requires the separately applied schema revision")
        finally:
            engine.dispose()
        transport = ["--uds", API_SOCKET, "--workers", "1"]
    else:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
        if settings.seed_demo_data:
            subprocess.run([sys.executable, "scripts/seed.py"], check=True)
        transport = ["--host", "0.0.0.0", "--port", "8000"]
    os.execvp(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "apps.api.main:app",
            "--no-proxy-headers",
            "--no-access-log",
            *transport,
        ],
    )


if __name__ == "__main__":
    main()
