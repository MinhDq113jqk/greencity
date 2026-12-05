"""Allow private attachments to belong to a cleaning task."""

from alembic import op
import sqlalchemy as sa


revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

SCHEMA = "greencity"


def upgrade():
    op.add_column("attachments", sa.Column("cleaning_task_id", sa.Uuid(), nullable=True), schema=SCHEMA)
    op.create_foreign_key(
        "fk_attachments_cleaning_task", "attachments", "cleaning_tasks", ["cleaning_task_id"], ["id"],
        source_schema=SCHEMA, referent_schema=SCHEMA, ondelete="CASCADE",
    )
    op.create_index("ix_attachments_cleaning_task_created", "attachments", ["cleaning_task_id", "created_at"], schema=SCHEMA)
    op.drop_constraint("attachments_one_parent", "attachments", type_="check", schema=SCHEMA)
    op.create_check_constraint(
        "attachments_one_parent", "attachments",
        "num_nonnulls(work_order_id, service_request_id, parcel_id, cleaning_task_id) = 1", schema=SCHEMA,
    )


def downgrade():
    op.drop_constraint("attachments_one_parent", "attachments", type_="check", schema=SCHEMA)
    # Validating the original constraint aborts the downgrade if cleaning evidence exists.
    op.create_check_constraint(
        "attachments_one_parent", "attachments",
        "num_nonnulls(work_order_id, service_request_id, parcel_id) = 1", schema=SCHEMA,
    )
    op.drop_index("ix_attachments_cleaning_task_created", table_name="attachments", schema=SCHEMA)
    op.drop_constraint("fk_attachments_cleaning_task", "attachments", type_="foreignkey", schema=SCHEMA)
    op.drop_column("attachments", "cleaning_task_id", schema=SCHEMA)
