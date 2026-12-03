"""Protect recovered idea tables from direct Data API access.

Revision ID: f01800000001
Revises: f01700000001
"""

import sqlalchemy as sa
from alembic import op

revision = "f01800000001"
down_revision = "f01700000001"
branch_labels = None
depends_on = None

IDEA_TABLES = (
    "investor_ideas",
    "investor_idea_decision_records",
    "investor_idea_evidence",
)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in IDEA_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'REVOKE ALL ON TABLE "{table}" FROM PUBLIC')
        for role in ("anon", "authenticated"):
            op.execute(sa.text(f"""DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    REVOKE ALL ON TABLE "{table}" FROM {role};
                END IF;
            END $$"""))


def downgrade() -> None:
    raise RuntimeError("Restore a verified backup to return to a prior deployment")
