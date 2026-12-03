"""investor ideas

Revision ID: f01600000001
Revises: a015a0020001, f01500000001
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

import packages.database.types

revision = "f01600000001"
down_revision: str | tuple[str, str] | None = ("a015a0020001", "f01500000001")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "investor_ideas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=True),
        sa.Column("hypothesis_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("thesis", sa.Text(), nullable=False),
        sa.Column("supporting_reasoning", sa.Text(), nullable=True),
        sa.Column("risks", sa.Text(), nullable=True),
        sa.Column("invalidation_condition", sa.Text(), nullable=True),
        sa.Column("horizon", sa.String(24), nullable=False),
        sa.Column("lifecycle", sa.String(24), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("decided_at", packages.database.types.UTCDateTime(), nullable=True),
        sa.Column("created_at", packages.database.types.UTCDateTime(), nullable=False),
        sa.Column("updated_at", packages.database.types.UTCDateTime(), nullable=False),
        sa.CheckConstraint("lifecycle IN ('DRAFT','RESEARCHING','READY_TO_TEST','DECIDED','CLOSED')", name="investor_idea_lifecycle_valid"),
        sa.CheckConstraint("decision IN ('UNDECIDED','TRADE','NO_TRADE')", name="investor_idea_decision_valid"),
        sa.CheckConstraint("horizon IN ('UNSPECIFIED','INTRADAY_DAY','SWING','LONG_TERM')", name="investor_idea_horizon_valid"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["hypothesis_id"], ["research_hypotheses.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_investor_ideas_workspace_id", "investor_ideas", ["workspace_id"])
    op.create_index("ix_investor_ideas_asset_id", "investor_ideas", ["asset_id"])
    op.create_index("ix_investor_ideas_hypothesis_id", "investor_ideas", ["hypothesis_id"])
    op.create_index("ix_investor_ideas_horizon", "investor_ideas", ["horizon"])
    op.create_index("ix_investor_ideas_lifecycle", "investor_ideas", ["lifecycle"])
    op.create_index("ix_investor_ideas_decision", "investor_ideas", ["decision"])
    op.create_index("ix_investor_idea_workspace_updated", "investor_ideas", ["workspace_id", "updated_at"])


def downgrade() -> None:
    op.drop_table("investor_ideas")
