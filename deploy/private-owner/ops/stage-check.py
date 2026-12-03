"""Fixture-only stage checks, run inside the isolated API container."""

import sys
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from packages.auth import native
from packages.core.config import get_settings
from packages.database.models import (
    LEGACY_USER_ID,
    LEGACY_WORKSPACE_ID,
    InvestorIdea,
    ScheduledTaskDefinition,
    ScheduledTaskOccurrence,
    SchedulerHeartbeat,
    Watchlist,
    WorkerInstance,
)
from packages.database.session import create_database_engine, make_session_factory

settings = get_settings()
assert settings.environment == "staging" and settings.auth_mode == "tailnet-owner"
assert "@database:5432/mil_stage" in settings.database_url
engine = create_database_engine()
factory = make_session_factory(engine)
name = "Release staging fixture"
login = "release-stage-fixture"


if sys.argv[1] == "seed":
    password = sys.stdin.readline().strip()
    assert len(password) == 48
    native.enroll(factory, engine, LEGACY_USER_ID, login, password)
    with factory.begin() as session:
        session.add(Watchlist(name=name, workspace_id=LEGACY_WORKSPACE_ID))
        session.add(
            InvestorIdea(
                workspace_id=LEGACY_WORKSPACE_ID, title=name, thesis="Synthetic stage fixture"
            )
        )
        session.add(
            ScheduledTaskDefinition(
                workspace_id=LEGACY_WORKSPACE_ID,
                name=name,
                task_type="DATA_FRESHNESS",
                schedule_type="INTERVAL",
                schedule={"seconds": 3600},
                timezone="UTC",
                next_due_at=datetime.now(UTC),
                checksum="a" * 64,
            )
        )
    print("Seeded native auth, ideas, watchlist and safe scheduled work at f017.")
elif sys.argv[1] == "verify":
    for _ in range(45):
        with factory() as session:
            fresh = datetime.now(UTC) - timedelta(seconds=90)
            scheduler = session.scalar(
                select(SchedulerHeartbeat.id)
                .where(
                    SchedulerHeartbeat.last_heartbeat_at >= fresh,
                    SchedulerHeartbeat.software_sha == settings.git_sha,
                )
                .limit(1)
            )
            ingestion = session.scalar(
                select(WorkerInstance.id).where(WorkerInstance.last_heartbeat_at >= fresh).limit(1)
            )
            operation = session.scalar(
                select(ScheduledTaskOccurrence.id)
                .join(ScheduledTaskDefinition)
                .where(
                    ScheduledTaskDefinition.name == name,
                    ScheduledTaskOccurrence.status == "SUCCEEDED",
                )
                .limit(1)
            )
        if scheduler and ingestion and operation:
            print(
                "Fresh scheduler and ingestion heartbeats and a completed operations task verified."
            )
            break
        time.sleep(1)
    else:
        raise RuntimeError("Missing observed scheduler, ingestion or operations-worker activity")
else:
    raise RuntimeError("Unknown fixture operation")
