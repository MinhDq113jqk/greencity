"""Store complete contact details for personal records."""
from alembic import op
import sqlalchemy as sa

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("persons", sa.Column("phone", sa.String(30)), schema="greencity")
    op.add_column("persons", sa.Column("email", sa.String(254)), schema="greencity")


def downgrade():
    op.drop_column("persons", "email", schema="greencity")
    op.drop_column("persons", "phone", schema="greencity")
