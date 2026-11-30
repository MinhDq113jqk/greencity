"""Store original electronic invoice files received from the issuing system."""
from alembic import op
import sqlalchemy as sa

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

TABLE = "issued_electronic_invoices"
SCHEMA = "greencity"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("billing_invoice_id", sa.Uuid(), sa.ForeignKey("greencity.billing_invoices.id", ondelete="RESTRICT"),
                  primary_key=True),
        sa.Column("recipient_person_id", sa.Uuid(), sa.ForeignKey("greencity.persons.id", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("seller_tax_id", sa.String(20), nullable=False),
        sa.Column("form_code", sa.String(20), nullable=False),
        sa.Column("series", sa.String(20), nullable=False),
        sa.Column("invoice_number", sa.String(20), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("xml_file", sa.LargeBinary(), nullable=False),
        sa.Column("pdf_file", sa.LargeBinary(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("seller_tax_id", "form_code", "series", "invoice_number",
                            name="uq_issued_electronic_invoice_reference"),
        schema=SCHEMA,
    )


def downgrade():
    if op.get_bind().scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {SCHEMA}.{TABLE})")):
        raise RuntimeError("Electronic invoice files are present. Preserve them before removing the table.")
    op.drop_table(TABLE, schema=SCHEMA)
