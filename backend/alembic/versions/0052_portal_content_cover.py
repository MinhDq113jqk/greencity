"""Add an optional cover image to resident content."""

from alembic import op
import sqlalchemy as sa

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("portal_content", sa.Column("image_bytes", sa.LargeBinary()), schema="greencity")
    op.add_column("portal_content", sa.Column("image_mime_type", sa.String(20)), schema="greencity")
    op.add_column("portal_content", sa.Column("image_alt", sa.String(200)), schema="greencity")


def downgrade():
    for column in ("image_alt", "image_mime_type", "image_bytes"):
        op.drop_column("portal_content", column, schema="greencity")
