"""Support multi-invoice and partial-amount online payment intents."""

from alembic import op
import sqlalchemy as sa

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
TABLE = "portal_payment_intents"


def upgrade():
    op.add_column(
        TABLE,
        sa.Column("invoice_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        schema=SCHEMA,
    )
    op.add_column(
        TABLE,
        sa.Column("allow_partial", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=SCHEMA,
    )
    op.execute(
        f"UPDATE {SCHEMA}.{TABLE} SET invoice_ids = json_build_array(invoice_id::text) "
        f"WHERE invoice_ids::text = '[]'"
    )


def downgrade():
    conn = op.get_bind()
    has_multi_or_partial = conn.execute(
        sa.text(
            f"SELECT 1 FROM {SCHEMA}.{TABLE} "
            "WHERE allow_partial IS TRUE OR json_array_length(invoice_ids) > 1 LIMIT 1"
        )
    ).scalar()
    if has_multi_or_partial:
        raise RuntimeError("Cannot downgrade 0043 while multi-invoice or partial payment intents exist")
    op.drop_column(TABLE, "allow_partial", schema=SCHEMA)
    op.drop_column(TABLE, "invoice_ids", schema=SCHEMA)
