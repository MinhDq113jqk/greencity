"""Add reminder_sent_at tracking and due index to service_request_appointments."""

from alembic import op
import sqlalchemy as sa

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

SCHEMA = "greencity"


def upgrade():
    op.add_column(
        "service_request_appointments",
        sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_sr_appointments_reminder_due",
        "service_request_appointments",
        ["tenant_id", "site_id", "starts_at"],
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'CONFIRMED' AND reminder_sent_at IS NULL"),
    )


def downgrade():
    op.drop_index(
        "ix_sr_appointments_reminder_due",
        table_name="service_request_appointments",
        schema=SCHEMA,
    )
    op.drop_column("service_request_appointments", "reminder_sent_at", schema=SCHEMA)
