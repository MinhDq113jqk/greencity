"""Bind staff invitations to a department head's effective role grant."""
from alembic import op
import sqlalchemy as sa

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("account_roles", sa.Column("can_provision_staff", sa.Boolean(), nullable=False,
                                             server_default=sa.false()), schema="greencity")
    op.add_column("account_invitations", sa.Column("issuer_role_id", sa.Uuid()), schema="greencity")
    op.add_column("account_invitations", sa.Column("staff_role", sa.String(50)), schema="greencity")
    op.add_column("account_invitations", sa.Column("delivery_channel", sa.String(12)), schema="greencity")


def downgrade():
    for column in ("delivery_channel", "staff_role", "issuer_role_id"):
        op.drop_column("account_invitations", column, schema="greencity")
    op.drop_column("account_roles", "can_provision_staff", schema="greencity")
