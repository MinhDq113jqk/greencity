"""Allow residents to add optional comments to survey responses."""

from alembic import op
import sqlalchemy as sa

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("community_responses", sa.Column("survey_comment", sa.String(1000)), schema="greencity")


def downgrade():
    op.drop_column("community_responses", "survey_comment", schema="greencity")
