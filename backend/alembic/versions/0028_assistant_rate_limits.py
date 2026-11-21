"""Persist a per-account request budget for GreenAssistant."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "assistant_rate_limits",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("requests", postgresql.ARRAY(sa.DateTime(timezone=True)), nullable=False),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_assistant_rate_limits")),
        sa.ForeignKeyConstraint(
            ["account_id"], ["greencity.accounts.id"],
            name=op.f("fk_assistant_rate_limits_account_id_accounts"), ondelete="CASCADE",
        ),
        schema="greencity",
    )


def downgrade():
    op.drop_table("assistant_rate_limits", schema="greencity")
