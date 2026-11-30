"""Register an invoice pair exported from the issuer, or stop delivering it through the portal."""
import argparse
from pathlib import Path
from uuid import UUID

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.config import Settings
from app.core.database import Database
from app.services.issued_invoices import MAX_INVOICE_FILE_BYTES, record_issued_invoice, withdraw_issued_invoice


def read_invoice_file(path):
    with path.open("rb") as stream:
        return stream.read(MAX_INVOICE_FILE_BYTES + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("invoice_id", type=UUID)
    parser.add_argument("billing_number")
    actions = parser.add_subparsers(dest="action", required=True)
    register = actions.add_parser("register")
    register.add_argument("--recipient-person-id", type=UUID, required=True)
    register.add_argument("--source", required=True)
    register.add_argument("--seller-tax-id", required=True)
    register.add_argument("--xml", type=Path, required=True)
    register.add_argument("--pdf", type=Path, required=True)
    register.add_argument("--confirmed-issued-pair", action="store_true", required=True,
                          help="Confirm the issuer, issuance status, PDF/XML pairing and intended recipient.")
    actions.add_parser("withdraw")
    args = parser.parse_args()
    database = Database(Settings())
    try:
        with database.get_session() as session:
            if args.action == "register":
                record_issued_invoice(
                    session, args.invoice_id, billing_number=args.billing_number,
                    recipient_person_id=args.recipient_person_id, source=args.source,
                    seller_tax_id=args.seller_tax_id, xml_file=read_invoice_file(args.xml), pdf_file=read_invoice_file(args.pdf),
                )
            else:
                withdraw_issued_invoice(session, args.invoice_id, billing_number=args.billing_number)
            session.commit()
    except IntegrityError:
        parser.exit(1, "Định danh hóa đơn điện tử đã được ghi nhận hoặc dữ liệu tham chiếu không hợp lệ.\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except (SQLAlchemyError, OSError):
        parser.exit(1, "Không đọc hoặc ghi được hồ sơ. Hãy kiểm tra tệp, kết nối và phiên bản cơ sở dữ liệu.\n")
    finally:
        database.close()
    print("Đã cập nhật tệp hóa đơn điện tử trên cổng cư dân.")


if __name__ == "__main__":
    main()
