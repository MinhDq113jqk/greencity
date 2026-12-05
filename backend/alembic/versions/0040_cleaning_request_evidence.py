"""Store private cleaning results separately from resident attachments."""

from alembic import op
import sqlalchemy as sa


revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
ATTACHMENTS = "attachments"
OLD_PARENTS = "work_order_id, service_request_id, parcel_id, cleaning_task_id"


def upgrade():
    op.add_column(ATTACHMENTS, sa.Column("cleaning_request_id", sa.Uuid(), nullable=True), schema=SCHEMA)
    op.add_column(ATTACHMENTS, sa.Column("cleaning_request_started_at", sa.DateTime(timezone=True), nullable=True), schema=SCHEMA)
    op.create_foreign_key(
        "fk_attachments_cleaning_request", ATTACHMENTS, "service_requests", ["cleaning_request_id"], ["id"],
        source_schema=SCHEMA, referent_schema=SCHEMA, ondelete="CASCADE",
    )
    op.create_index("ix_attachments_cleaning_request_round", ATTACHMENTS,
                    ["cleaning_request_id", "cleaning_request_started_at", "created_at"], schema=SCHEMA)
    op.create_check_constraint("attachments_cleaning_request_round", ATTACHMENTS,
                               "(cleaning_request_id IS NULL) = (cleaning_request_started_at IS NULL)", schema=SCHEMA)
    op.drop_constraint("attachments_one_parent", ATTACHMENTS, type_="check", schema=SCHEMA)
    op.create_check_constraint("attachments_one_parent", ATTACHMENTS,
                               f"num_nonnulls({OLD_PARENTS}, cleaning_request_id) = 1", schema=SCHEMA)


def downgrade():
    op.drop_constraint("attachments_one_parent", ATTACHMENTS, type_="check", schema=SCHEMA)
    # Validate the old rule before dropping columns so a downgrade cannot discard photos.
    op.create_check_constraint("attachments_one_parent", ATTACHMENTS,
                               f"num_nonnulls({OLD_PARENTS}) = 1", schema=SCHEMA)
    op.drop_constraint("attachments_cleaning_request_round", ATTACHMENTS, type_="check", schema=SCHEMA)
    op.drop_index("ix_attachments_cleaning_request_round", table_name=ATTACHMENTS, schema=SCHEMA)
    op.drop_constraint("fk_attachments_cleaning_request", ATTACHMENTS, type_="foreignkey", schema=SCHEMA)
    op.drop_column(ATTACHMENTS, "cleaning_request_started_at", schema=SCHEMA)
    op.drop_column(ATTACHMENTS, "cleaning_request_id", schema=SCHEMA)
