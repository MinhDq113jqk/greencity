from alembic import op
import sqlalchemy as sa


revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
PARENTS = "work_order_id, service_request_id, parcel_id, cleaning_task_id, cleaning_request_id"
LOOKUPS = (("resident_vehicles", "plate"), ("resident_credentials", "code"), ("visitor_parking", "plate"))


def parent_constraint(columns):
    op.drop_constraint("attachments_one_parent", "attachments", schema=SCHEMA, type_="check")
    op.create_check_constraint("attachments_one_parent", "attachments", f"num_nonnulls({columns}) = 1", schema=SCHEMA)


def upgrade():
    for column, parent in (("security_incident_id", "security_incidents"), ("operations_record_id", "operations_records")):
        op.add_column("attachments", sa.Column(column, sa.Uuid(), sa.ForeignKey(
            f"greencity.{parent}.id", ondelete="CASCADE")), schema=SCHEMA)
    op.add_column("attachments", sa.Column("evidence_stage", sa.String(20), nullable=False, server_default="GENERAL"), schema=SCHEMA)
    op.add_column("attachments", sa.Column("published_to_resident", sa.Boolean(), nullable=False, server_default="false"), schema=SCHEMA)
    op.add_column("attachments", sa.Column("revoked_at", sa.DateTime(timezone=True)), schema=SCHEMA)
    op.create_check_constraint("evidence_stage", "attachments", "evidence_stage IN ('BEFORE','AFTER','GENERAL')", schema=SCHEMA)
    parent_constraint(PARENTS + ", security_incident_id, operations_record_id")
    op.create_index("ix_attachments_incident", "attachments", ["security_incident_id"], schema=SCHEMA)
    op.create_index("ix_attachments_record_created", "attachments", ["operations_record_id", "created_at"], schema=SCHEMA)
    op.add_column("security_incident_evidence", sa.Column("attachment_id", sa.Uuid(), sa.ForeignKey(
        "greencity.attachments.id", ondelete="SET NULL")), schema=SCHEMA)
    op.create_index("uq_security_evidence_attachment", "security_incident_evidence", ["attachment_id"], unique=True,
                    postgresql_where=sa.text("attachment_id IS NOT NULL"), schema=SCHEMA)
    for table, column in LOOKUPS:
        expression = sa.text(f"lower(regexp_replace({column}, '[^a-zA-Z0-9]', '', 'g'))")
        op.create_index(f"ix_{table}_lookup", table, ["tenant_id", "site_id", expression], schema=SCHEMA)


def downgrade():
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM greencity.attachments WHERE security_incident_id IS NOT NULL "
        "OR operations_record_id IS NOT NULL OR evidence_stage <> 'GENERAL')"
    )):
        raise RuntimeError("Cannot downgrade while field evidence or staged work order photos exist.")
    for table, _ in LOOKUPS:
        op.drop_index(f"ix_{table}_lookup", table_name=table, schema=SCHEMA)
    op.drop_column("security_incident_evidence", "attachment_id", schema=SCHEMA)
    parent_constraint(PARENTS)
    op.drop_constraint("evidence_stage", "attachments", schema=SCHEMA, type_="check")
    for column in ("revoked_at", "published_to_resident", "evidence_stage", "operations_record_id", "security_incident_id"):
        op.drop_column("attachments", column, schema=SCHEMA)
