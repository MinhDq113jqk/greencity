"""Identify the payment provider and retain the QR issued for an intent."""
from alembic import op
import sqlalchemy as sa

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

SCHEMA = "greencity"
TABLE = "portal_payment_intents"
UNIQUE = "uq_portal_payment_intents_provider"
CHECK = "ck_portal_payment_intents_portal_payment_intents_provider"


def upgrade():
    op.add_column(TABLE, sa.Column("provider", sa.String(8), nullable=False, server_default="VNPAY"), schema=SCHEMA)
    op.add_column(TABLE, sa.Column("vietqr_bank_account", sa.String(64)), schema=SCHEMA)
    op.add_column(TABLE, sa.Column("vietqr_payload", sa.String(1000)), schema=SCHEMA)
    op.create_check_constraint(op.f(CHECK), TABLE, "provider IN ('VNPAY','VIETQR')", schema=SCHEMA)
    op.drop_constraint(UNIQUE, TABLE, schema=SCHEMA, type_="unique")
    op.create_unique_constraint(UNIQUE, TABLE, ["provider", "provider_transaction"], schema=SCHEMA)


def downgrade():
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM greencity.portal_payment_intents WHERE provider = 'VIETQR')"
    )):
        raise RuntimeError("VietQR payment records require revision 0031 or newer.")
    op.drop_constraint(UNIQUE, TABLE, schema=SCHEMA, type_="unique")
    op.create_unique_constraint(UNIQUE, TABLE, ["provider_transaction"], schema=SCHEMA)
    op.drop_constraint(op.f(CHECK), TABLE, schema=SCHEMA, type_="check")
    for column in ("vietqr_payload", "vietqr_bank_account", "provider"):
        op.drop_column(TABLE, column, schema=SCHEMA)
