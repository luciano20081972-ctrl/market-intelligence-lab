"""durable investor idea provenance

Revision ID: f01700000001
Revises: f01600000001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import packages.database.types

revision = "f01700000001"
down_revision: str | tuple[str, str] | None = "f01600000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "investor_idea_decision_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("idea_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("decision_context", sa.JSON(), nullable=False),
        sa.Column("recorded_at", packages.database.types.UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "decision IN ('UNDECIDED','TRADE','NO_TRADE')",
            name="investor_idea_decision_record_decision_valid",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["idea_id"], ["investor_ideas.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["user_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_investor_idea_decision_records_workspace_id",
        "investor_idea_decision_records",
        ["workspace_id"],
    )
    op.create_index(
        "ix_investor_idea_decision_records_idea_id", "investor_idea_decision_records", ["idea_id"]
    )
    op.create_index(
        "ix_investor_idea_decision_records_actor_user_id",
        "investor_idea_decision_records",
        ["actor_user_id"],
    )
    op.create_index(
        "ix_investor_idea_decision_records_decision", "investor_idea_decision_records", ["decision"]
    )
    op.create_index(
        "ix_investor_idea_decision_records_recorded_at",
        "investor_idea_decision_records",
        ["recorded_at"],
    )
    op.create_index(
        "ix_investor_idea_decision_workspace_recorded",
        "investor_idea_decision_records",
        ["workspace_id", "recorded_at"],
    )

    op.create_table(
        "investor_idea_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("idea_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("relationship", sa.String(16), nullable=False),
        sa.Column("created_at", packages.database.types.UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "relationship IN ('SUPPORTING','CONTRADICTING','CONSIDERED')",
            name="investor_idea_evidence_relationship_valid",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["idea_id"], ["investor_ideas.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["evidence_id"], ["evidence_records.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "idea_id", "evidence_id", "relationship", name="uq_investor_idea_evidence"
        ),
    )
    op.create_index(
        "ix_investor_idea_evidence_workspace_id", "investor_idea_evidence", ["workspace_id"]
    )
    op.create_index("ix_investor_idea_evidence_idea_id", "investor_idea_evidence", ["idea_id"])
    op.create_index(
        "ix_investor_idea_evidence_evidence_id", "investor_idea_evidence", ["evidence_id"]
    )

    with op.batch_alter_table("backtest_runs") as batch:
        batch.add_column(sa.Column("originating_idea_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_backtest_runs_originating_idea_id",
            "investor_ideas",
            ["originating_idea_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_index("ix_backtest_runs_originating_idea_id", ["originating_idea_id"])
    with op.batch_alter_table("paper_orders") as batch:
        batch.add_column(sa.Column("originating_decision_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_paper_orders_originating_decision_id",
            "investor_idea_decision_records",
            ["originating_decision_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_index("ix_paper_orders_originating_decision_id", ["originating_decision_id"])


def downgrade() -> None:
    with op.batch_alter_table("paper_orders") as batch:
        batch.drop_index("ix_paper_orders_originating_decision_id")
        batch.drop_constraint("fk_paper_orders_originating_decision_id", type_="foreignkey")
        batch.drop_column("originating_decision_id")
    with op.batch_alter_table("backtest_runs") as batch:
        batch.drop_index("ix_backtest_runs_originating_idea_id")
        batch.drop_constraint("fk_backtest_runs_originating_idea_id", type_="foreignkey")
        batch.drop_column("originating_idea_id")
    op.drop_table("investor_idea_evidence")
    op.drop_table("investor_idea_decision_records")
