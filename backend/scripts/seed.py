from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Database
from app.core.security import hash_password, verify_password
from app.services.private_storage import verified_private_path, write_private_bytes
from app.models.account import Account, AccountRole
from app.models.billing import AccountingPeriod, BillingAccount, FeePolicy, FeePolicyVersion
from app.models.building import Building
from app.models.enums import RelationshipTypeEnum, RoleEnum, UnitStatusEnum
from app.models.person import Person, UnitPersonRelationship
from app.models.operations import CleaningArea, CleaningRoute, CleaningRouteStop, PatrolPoint
from app.models.site import Site
from app.models.service import ServiceCategory
from app.models.tenant import Tenant
from app.models.unit import Unit


DEMO_ACCOUNT_USERNAMES = (
    "admin_demo",
    "director_west",
    "commercial_west",
    "cskh_west",
    "cskh_east",
    "accountant_west",
    "techlead_west",
    "technician_west",
    "cleaning_west",
    "security_west",
    "resident_west",
    "merchant_west",
)


def load_demo_seed_credentials(settings: Settings) -> dict[str, str]:
    """Load one distinct, source-external credential per demo account."""
    if settings.app_env not in {"development", "test"}:
        raise RuntimeError("Demo seed is permitted only in development or test environments")
    if not settings.demo_seed_enabled:
        raise RuntimeError("Demo seed is disabled; set DEMO_SEED_ENABLED=true explicitly")
    if settings.demo_seed_credentials_json is None:
        raise RuntimeError("Demo seed credentials are required and must stay outside source control")
    try:
        raw_credentials = json.loads(settings.demo_seed_credentials_json.get_secret_value())
    except (TypeError, json.JSONDecodeError):
        raise ValueError("Demo seed credentials must be valid JSON") from None
    if not isinstance(raw_credentials, dict) or set(raw_credentials) != set(DEMO_ACCOUNT_USERNAMES):
        raise ValueError("Demo seed credentials must contain exactly the configured demo usernames")
    credentials = {username: raw_credentials[username] for username in DEMO_ACCOUNT_USERNAMES}
    if any(not isinstance(password, str) or len(password.encode("utf-8")) < 16
           for password in credentials.values()):
        raise ValueError("Each demo seed credential must be a distinct string of at least 16 bytes")
    if len(set(credentials.values())) != len(credentials):
        raise ValueError("Each demo account requires a distinct credential")
    return credentials


SEED_GREENFIT_PDF_BYTES = b"%PDF-1.4\n% GreenFit seed permit\n%%EOF\n"


def seed_database(
    session: Session,
    demo_credentials: dict[str, str],
    *,
    account_usernames: dict[str, str] | None = None,
    private_storage_path: Path | None = None,
) -> None:
    storage_root = Path(private_storage_path) if private_storage_path is not None else Settings().private_storage_path
    # 1. Tenant
    tenant = session.execute(
        select(Tenant).where(Tenant.name == "GreenCity Corporation")
    ).scalar_one_or_none()
    if not tenant:
        tenant = Tenant(name="GreenCity Corporation")
        session.add(tenant)
        session.flush()

    # 2. Two Sites: West (Demo) & East (Isolation Test)
    site_west = session.execute(
        select(Site).where(Site.tenant_id == tenant.id, Site.code == "GC-WEST")
    ).scalar_one_or_none()
    if not site_west:
        site_west = Site(
            tenant_id=tenant.id,
            code="GC-WEST",
            name="GreenCity West",
            address="Đại lộ Ánh Sao, Khu đô thị Tây GreenCity, Hà Nội",
        )
        session.add(site_west)
        session.flush()

    site_east = session.execute(
        select(Site).where(Site.tenant_id == tenant.id, Site.code == "GC-EAST")
    ).scalar_one_or_none()
    if not site_east:
        site_east = Site(
            tenant_id=tenant.id,
            code="GC-EAST",
            name="GreenCity East",
            address="Đường Hoa Ban, Khu đô thị Đông GreenCity, Hà Nội",
        )
        session.add(site_east)
        session.flush()

    # 3. Buildings
    building_w1 = session.execute(
        select(Building).where(Building.site_id == site_west.id, Building.code == "W1")
    ).scalar_one_or_none()
    if not building_w1:
        building_w1 = Building(
            site_id=site_west.id,
            code="W1",
            name="Tòa Tháp Ruby W1",
            floors_count=25,
        )
        session.add(building_w1)
        session.flush()

    building_e1 = session.execute(
        select(Building).where(Building.site_id == site_east.id, Building.code == "E1")
    ).scalar_one_or_none()
    if not building_e1:
        building_e1 = Building(
            site_id=site_east.id,
            code="E1",
            name="Tòa Tháp Diamond E1",
            floors_count=20,
        )
        session.add(building_e1)
        session.flush()

    # R2 request taxonomy is site-scoped and intentionally contains no PII.
    for site, building in ((site_west, building_w1), (site_east, building_e1)):
        category = session.execute(select(ServiceCategory).where(
            ServiceCategory.tenant_id == tenant.id,
            ServiceCategory.site_id == site.id,
            ServiceCategory.code == "TECHNICAL",
        )).scalar_one_or_none()
        if category is None:
            session.add(ServiceCategory(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building.id,
                code="TECHNICAL",
                name="Yêu cầu kỹ thuật",
                sla_minutes=240,
                is_active=True,
                version=1,
            ))

        # Seed catalogues only; operational history is created by R3 flows.
        route = session.execute(select(CleaningRoute).where(
            CleaningRoute.tenant_id == tenant.id,
            CleaningRoute.site_id == site.id,
            CleaningRoute.code == "CLN-LOBBY",
        )).scalar_one_or_none()
        if route is None:
            route = CleaningRoute(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                code="CLN-LOBBY", name="Tuyến sảnh chính", is_active=True, version=1,
            )
            session.add(route)
            session.flush()

        area = session.execute(select(CleaningArea).where(
            CleaningArea.tenant_id == tenant.id,
            CleaningArea.site_id == site.id,
            CleaningArea.code == "LOBBY",
        )).scalar_one_or_none()
        if area is None:
            area = CleaningArea(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                code="LOBBY", name="Sảnh chính", is_active=True, version=1,
            )
            session.add(area)
            session.flush()

        route_stop = session.execute(select(CleaningRouteStop).where(
            CleaningRouteStop.route_id == route.id,
            CleaningRouteStop.cleaning_area_id == area.id,
        )).scalar_one_or_none()
        if route_stop is None:
            session.add(CleaningRouteStop(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                route_id=route.id, cleaning_area_id=area.id, position=1,
                checklist_template=[
                    {"label": "Sàn sạch và khô", "required": True},
                    {"label": "Thùng rác đã kiểm tra", "required": True},
                ],
                version=1,
            ))

        patrol_point = session.execute(select(PatrolPoint).where(
            PatrolPoint.tenant_id == tenant.id,
            PatrolPoint.site_id == site.id,
            PatrolPoint.code == "SEC-LOBBY",
        )).scalar_one_or_none()
        if patrol_point is None:
            session.add(PatrolPoint(
                tenant_id=tenant.id, site_id=site.id, building_id=building.id,
                code="SEC-LOBBY", name="Điểm tuần tra sảnh chính", is_active=True, version=1,
            ))

    # 4. Units
    unit_w101 = session.execute(
        select(Unit).where(Unit.building_id == building_w1.id, Unit.unit_number == "W1-0101")
    ).scalar_one_or_none()
    if not unit_w101:
        unit_w101 = Unit(
            building_id=building_w1.id,
            unit_number="W1-0101",
            floor=1,
            area_m2=78.5,
            status=UnitStatusEnum.OCCUPIED,
            version=1,
        )
        session.add(unit_w101)
        session.flush()

    unit_w102 = session.execute(
        select(Unit).where(Unit.building_id == building_w1.id, Unit.unit_number == "W1-0102")
    ).scalar_one_or_none()
    if not unit_w102:
        unit_w102 = Unit(
            building_id=building_w1.id,
            unit_number="W1-0102",
            floor=1,
            area_m2=81.25,
            status=UnitStatusEnum.OCCUPIED,
            version=1,
        )
        session.add(unit_w102)
        session.flush()

    unit_w103 = session.execute(
        select(Unit).where(Unit.building_id == building_w1.id, Unit.unit_number == "W1-0103")
    ).scalar_one_or_none()
    if not unit_w103:
        unit_w103 = Unit(
            building_id=building_w1.id,
            unit_number="W1-0103",
            floor=1,
            area_m2=69.75,
            status=UnitStatusEnum.OCCUPIED,
            version=1,
        )
        session.add(unit_w103)
        session.flush()

    unit_e101 = session.execute(
        select(Unit).where(Unit.building_id == building_e1.id, Unit.unit_number == "E1-0201")
    ).scalar_one_or_none()
    if not unit_e101:
        unit_e101 = Unit(
            building_id=building_e1.id,
            unit_number="E1-0201",
            floor=2,
            area_m2=92.0,
            status=UnitStatusEnum.OCCUPIED,
            version=1,
        )
        session.add(unit_e101)
        session.flush()

    # 5. Persons & Unit Relationships (No real PII)
    person_an = session.execute(
        select(Person).where(Person.tenant_id == tenant.id, Person.phone_masked == "090***0001")
    ).scalar_one_or_none()
    if not person_an:
        person_an = Person(
            tenant_id=tenant.id,
            full_name="Nguyễn Văn An",
            phone_masked="090***0001",
            email_masked="an.nv***@greencity.vn",
        )
        session.add(person_an)
        session.flush()

    rel_w101 = session.execute(
        select(UnitPersonRelationship).where(
            UnitPersonRelationship.unit_id == unit_w101.id,
            UnitPersonRelationship.person_id == person_an.id,
        )
    ).scalar_one_or_none()
    if not rel_w101:
        rel_w101 = UnitPersonRelationship(
            unit_id=unit_w101.id,
            person_id=person_an.id,
            relationship_type=RelationshipTypeEnum.OWNER,
            ownership_ratio=Decimal("1.0000"),
            valid_from=date(2025, 1, 1),
        )
        session.add(rel_w101)

    for unit, relationship_type, ownership_ratio in (
        (unit_w102, RelationshipTypeEnum.OWNER, Decimal("0.5000")),
        (unit_w103, RelationshipTypeEnum.TENANT, None),
    ):
        relationship = session.execute(
            select(UnitPersonRelationship).where(
                UnitPersonRelationship.unit_id == unit.id,
                UnitPersonRelationship.person_id == person_an.id,
                UnitPersonRelationship.relationship_type == relationship_type,
                UnitPersonRelationship.valid_from == date(2025, 1, 1),
            )
        ).scalar_one_or_none()
        if relationship is None:
            session.add(UnitPersonRelationship(
                unit_id=unit.id,
                person_id=person_an.id,
                relationship_type=relationship_type,
                ownership_ratio=ownership_ratio,
                valid_from=date(2025, 1, 1),
            ))

    person_binh = session.execute(
        select(Person).where(Person.tenant_id == tenant.id, Person.phone_masked == "090***0002")
    ).scalar_one_or_none()
    if not person_binh:
        person_binh = Person(
            tenant_id=tenant.id,
            full_name="Trần Thị Bình",
            phone_masked="090***0002",
            email_masked="binh.tt***@greencity.vn",
        )
        session.add(person_binh)
        session.flush()

    rel_e101 = session.execute(
        select(UnitPersonRelationship).where(
            UnitPersonRelationship.unit_id == unit_e101.id,
            UnitPersonRelationship.person_id == person_binh.id,
        )
    ).scalar_one_or_none()
    if not rel_e101:
        rel_e101 = UnitPersonRelationship(
            unit_id=unit_e101.id,
            person_id=person_binh.id,
            relationship_type=RelationshipTypeEnum.OWNER,
            ownership_ratio=Decimal("1.0000"),
            valid_from=date(2025, 1, 1),
        )
        session.add(rel_e101)

    # 6. Accounts and Roles. Credentials are injected by the explicit seed
    # guard above; do not add a source-derived fallback here.
    accounts_data = [
        ("admin_demo", "Quản Trị Viên", [RoleEnum.ADMIN], None),
        ("director_west", "Giám Đốc BQL West", [RoleEnum.DIRECTOR], site_west.id),
        ("commercial_west", "Trưởng Phòng Kinh Doanh West", [RoleEnum.COMMERCIAL_MANAGER], site_west.id),
        ("cskh_west", "Lễ Tân CSKH West", [RoleEnum.CSKH], site_west.id),
        ("cskh_east", "Lễ Tân CSKH East", [RoleEnum.CSKH], site_east.id),
        ("accountant_west", "Kế Toán Viên West", [RoleEnum.ACCOUNTANT], site_west.id),
        ("techlead_west", "Trưởng Kỹ Thuật West", [RoleEnum.TECHNICAL_LEAD], site_west.id),
        ("technician_west", "Kỹ Thuật Viên West", [RoleEnum.TECHNICIAN], site_west.id),
        ("cleaning_west", "Nhân Viên Vệ Sinh West", [RoleEnum.CLEANING], site_west.id),
        ("security_west", "Nhân Viên An Ninh West", [RoleEnum.SECURITY], site_west.id),
        ("merchant_west", "Đại Diện GreenFit West", [RoleEnum.MERCHANT], site_west.id),
    ]

    for username, full_name, roles, site_id in accounts_data:
        seed_username = username
        username = (account_usernames or {}).get(username, username)
        account = session.execute(
            select(Account).where(Account.tenant_id == tenant.id, Account.username == username)
        ).scalar_one_or_none()
        if not account:
            account = Account(
                tenant_id=tenant.id,
                username=username,
                hashed_password=hash_password(demo_credentials[seed_username]),
                full_name=full_name,
                is_active=True,
                must_change_password=True,
            )
            session.add(account)
            session.flush()
        elif not verify_password(demo_credentials[seed_username], account.hashed_password):
            # Do not silently rotate an existing credential: it hides an
            # operationally important change and would make repeat seed unsafe.
            raise RuntimeError(
                f"Existing demo account {username!r} has a different credential; "
                "use an explicit rotation or rebuild the disposable database"
            )

        # Provision only these named demo accounts; never infer scope for arbitrary
        # existing users. Legacy site-only grants for building roles remain inert.
        for role in roles:
            building_id = None
            if role in {RoleEnum.CSKH, RoleEnum.TECHNICAL_LEAD, RoleEnum.SECURITY, RoleEnum.MERCHANT}:
                building_id = building_w1.id if site_id == site_west.id else building_e1.id
            existing_grant = session.execute(select(AccountRole).where(
                AccountRole.account_id == account.id, AccountRole.role == role,
                AccountRole.site_id == site_id, AccountRole.building_id == building_id,
            )).scalar_one_or_none()
            if existing_grant is None:
                acc_role = AccountRole(
                    account_id=account.id,
                    role=role,
                    site_id=site_id,
                    building_id=building_id,
                )
                session.add(acc_role)

    # R6 resident demo identity: link through the trusted Person relationship
    # created above.  Re-running seed is safe; a conflicting existing link is
    # rejected rather than silently widening a resident's scope.
    resident_account = session.execute(select(Account).where(
        Account.tenant_id == tenant.id,
        Account.username == "resident_west",
    )).scalar_one_or_none()
    if resident_account is None:
        resident_account = Account(
            tenant_id=tenant.id,
            username="resident_west",
            hashed_password=hash_password(demo_credentials["resident_west"]),
            full_name=person_an.full_name,
            is_active=True,
            must_change_password=True,
            person_id=person_an.id,
        )
        session.add(resident_account)
        session.flush()
    elif not verify_password(demo_credentials["resident_west"], resident_account.hashed_password):
        raise RuntimeError(
            "Existing demo account 'resident_west' has a different credential; "
            "use an explicit rotation or rebuild the disposable database"
        )
    elif resident_account.person_id not in (None, person_an.id):
        raise ValueError("resident_west is already linked to a different Person")
    elif resident_account.person_id is None:
        resident_account.person_id = person_an.id
        session.flush()
    resident_role = session.execute(select(AccountRole).where(
        AccountRole.account_id == resident_account.id,
        AccountRole.role == RoleEnum.RESIDENT,
        AccountRole.site_id == site_west.id,
        AccountRole.building_id == building_w1.id,
    )).scalar_one_or_none()
    if resident_role is None:
        session.add(AccountRole(
            account_id=resident_account.id,
            role=RoleEnum.RESIDENT,
            site_id=site_west.id,
            building_id=building_w1.id,
        ))

    # R4 seeds only stable billing setup. It never creates invoice, payment,
    # allocation, credit, unmatched-payment, or AR-ledger history.
    for site, building, unit in (
        (site_west, building_w1, unit_w101),
        (site_east, building_e1, unit_e101),
    ):
        billing_account = session.execute(select(BillingAccount).where(
            BillingAccount.building_id == building.id,
            BillingAccount.unit_id == unit.id,
        )).scalar_one_or_none()
        if billing_account is None:
            session.add(BillingAccount(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building.id,
                unit_id=unit.id,
                account_number=f"BA-{unit.unit_number}",
                status="ACTIVE",
                opened_on=date(2025, 1, 1),
                version=1,
            ))

        policy = session.execute(select(FeePolicy).where(
            FeePolicy.building_id == building.id,
            FeePolicy.code == "MGMT-MONTHLY",
        )).scalar_one_or_none()
        if policy is None:
            policy = FeePolicy(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building.id,
                code="MGMT-MONTHLY",
                name="Phí quản lý tháng",
                is_active=True,
            )
            session.add(policy)
            session.flush()
        if session.execute(select(FeePolicyVersion).where(
            FeePolicyVersion.fee_policy_id == policy.id,
            FeePolicyVersion.version_number == 1,
        )).scalar_one_or_none() is None:
            session.add(FeePolicyVersion(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building.id,
                fee_policy_id=policy.id,
                version_number=1,
                effective_from=date(2025, 1, 1),
                unit_rate_vnd=0,
                version=1,
            ))

        if session.execute(select(AccountingPeriod).where(
            AccountingPeriod.building_id == building.id,
            AccountingPeriod.period_key == "2026-09",
        )).scalar_one_or_none() is None:
            session.add(AccountingPeriod(
                tenant_id=tenant.id,
                site_id=site.id,
                building_id=building.id,
                period_key="2026-09",
                period_start=date(2026, 9, 1),
                period_end=date(2026, 9, 30),
                status="OPEN",
                version=1,
            ))

    # Commercial Space & Compliant Active Demo Business in GC-WEST
    from datetime import UTC, datetime
    import hashlib
    from app.models.commercial_business import (
        CommercialBusiness,
        CommercialBusinessLicense,
        CommercialCategoryPolicy,
        CommercialDocument,
    )
    from app.models.property import PropertyNode

    director_acc = session.scalar(select(Account).where(Account.tenant_id == tenant.id, Account.username == "director_west"))
    commercial_acc = session.scalar(select(Account).where(Account.tenant_id == tenant.id, Account.username == "commercial_west"))
    techlead_acc = session.scalar(select(Account).where(Account.tenant_id == tenant.id, Account.username == "techlead_west"))
    merchant_acc = session.scalar(select(Account).where(Account.tenant_id == tenant.id, Account.username == "merchant_west"))

    shop_node = session.scalar(select(PropertyNode).where(
        PropertyNode.site_id == site_west.id, PropertyNode.code == "SHOP-W1-G01",
    ))
    if shop_node is None and commercial_acc is not None:
        shop_node = PropertyNode(
            tenant_id=tenant.id,
            site_id=site_west.id,
            building_id=building_w1.id,
            account_id=commercial_acc.id,
            kind="COMMERCIAL_SPACE",
            code="SHOP-W1-G01",
            name="Shophouse Khối đế Tầng G - W1-G01",
            status="ACTIVE",
            data={"floor_label": "Tầng G · Sảnh Ruby W1", "area_m2": 180},
        )
        session.add(shop_node)
        session.flush()

    gym_policy = session.scalar(select(CommercialCategoryPolicy).where(
        CommercialCategoryPolicy.site_id == site_west.id,
        CommercialCategoryPolicy.building_id == building_w1.id,
        CommercialCategoryPolicy.category == "GYM",
        CommercialCategoryPolicy.policy_version == 1,
    ))
    if gym_policy is None and commercial_acc is not None and director_acc is not None:
        gym_policy = CommercialCategoryPolicy(
            tenant_id=tenant.id,
            site_id=site_west.id,
            building_id=building_w1.id,
            account_id=commercial_acc.id,
            category="GYM",
            policy_version=1,
            effective_from=date(2025, 1, 1),
            legal_basis=(
                "Luật Thể dục, thể thao (sửa đổi 2018); Nghị định 36/2019/NĐ-CP & Nghị định 31/2024/NĐ-CP; "
                "Luật PCCC & CNCH 55/2024/QH15 & Nghị định 105/2025/NĐ-CP; QCVN 26:2010/BTNMT"
            ),
            allowed=True,
            max_active_count=3,
            default_max_staff_cards=8,
            survey_vote_threshold=20,
            activity_permit_rules={
                "base_permits": ["BUSINESS_REGISTRATION", "FIRE_SAFETY_DOSSIER"],
                "alteration_permits": ["FIRE_ACCEPTANCE_DOC"],
                "technical_review_required": True,
            },
            quiet_hours_rule="Giới hạn độ ồn truyền âm kết cấu <= 55 dBA; khung giờ 05:30–22:00",
            status="APPROVED",
            approved_by_id=director_acc.id,
            approved_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        session.add(gym_policy)
        session.flush()

    demo_biz = session.scalar(select(CommercialBusiness).where(
        CommercialBusiness.site_id == site_west.id, CommercialBusiness.code == "BIZ-W1-000001",
    ))
    if demo_biz is None and shop_node is not None and commercial_acc and director_acc and techlead_acc and merchant_acc and gym_policy:
        demo_biz = CommercialBusiness(
            tenant_id=tenant.id,
            site_id=site_west.id,
            building_id=building_w1.id,
            account_id=commercial_acc.id,
            code="BIZ-W1-000001",
            property_node_id=shop_node.id,
            owner_account_id=merchant_acc.id,
            representative_name="Đại Diện GreenFit West",
            representative_phone_masked="091***8899",
            representative_email="contact@greenfit.example",
            identity_type="TAX_ID",
            identity_hash=hashlib.sha256(b"demo-merchant-tax-0109988776").hexdigest(),
            brand_name="GreenFit Gym & Yoga",
            legal_name="Công ty TNHH Thể thao GreenFit Việt Nam",
            tax_code="0109988776",
            category="GYM",
            operation_profile={"high_impact_vibration": True, "structural_or_mep_alteration": False},
            submitted_policy_id=gym_policy.id,
            applied_policy_id=gym_policy.id,
            required_permits_snapshot=["BUSINESS_REGISTRATION", "FIRE_SAFETY_DOSSIER"],
            description="Trung tâm thể hình, Yoga và Pilates tiêu chuẩn chống rung sàn cho cư dân Tòa Ruby W1.",
            service_tags=["gym", "yoga", "pilates", "fitness", "the hinh"],
            operating_hours={
                "mon": "05:30-22:00", "tue": "05:30-22:00", "wed": "05:30-22:00",
                "thu": "05:30-22:00", "fri": "05:30-22:00", "sat": "06:00-21:30", "sun": "06:00-21:00",
            },
            hotline="02473008899",
            contact_email="contact@greenfit.example",
            floor_label="Tầng G · W1-G01",
            wayfinding_note="Từ sảnh thang máy Tòa Ruby W1 rẽ trái 15m cạnh lối dạo bộ nội khu.",
            area_m2=Decimal("180.00"),
            resident_perk="Giảm 15% gói hội viên 12 tháng và miễn phí 3 buổi tập thử khi xuất trình thẻ cư dân GreenCity.",
            directory_visible=True,
            max_staff_cards=8,
            status="ACTIVE",
            compliance_status="COMPLIANT",
            technical_review_required=True,
            technical_review_status="APPROVED",
            technical_review_notes="Đạt tiêu chuẩn đệm sàn chống rung 25mm và thông gió tươi.",
            submitted_by_id=commercial_acc.id,
            commercial_reviewed_by_id=commercial_acc.id,
            technical_reviewed_by_id=techlead_acc.id,
            approved_by_id=director_acc.id,
            approved_at=datetime(2026, 1, 15, tzinfo=UTC),
        )
        session.add(demo_biz)
        session.flush()
        seed_pdf_sha = hashlib.sha256(SEED_GREENFIT_PDF_BYTES).hexdigest()
        seed_storage_key = f"commercial/{tenant.id}/{site_west.id}/seed-greenfit-permits"
        write_private_bytes(storage_root, seed_storage_key, SEED_GREENFIT_PDF_BYTES)
        seed_doc = CommercialDocument(
            tenant_id=tenant.id,
            site_id=site_west.id,
            building_id=building_w1.id,
            account_id=commercial_acc.id,
            business_id=demo_biz.id,
            doc_category="PERMIT",
            title="Hồ sơ pháp lý & PCCC GreenFit Gym (Mẫu)",
            original_name="greenfit-permits-seed.pdf",
            storage_key=seed_storage_key,
            mime_type="application/pdf",
            size_bytes=len(SEED_GREENFIT_PDF_BYTES),
            sha256=seed_pdf_sha,
            quarantined=False,
        )
        session.add(seed_doc)
        session.flush()
        for lic_type, lic_no, authority, exp in (
            ("BUSINESS_REGISTRATION", "0109988776", "Phòng Đăng ký kinh doanh - Sở Tài chính Hà Nội", None),
            ("FIRE_SAFETY_DOSSIER", "HS-PCCC-W1-2026-01", "Công an PCCC & CNCH Khu vực", date(2028, 12, 31)),
        ):
            session.add(CommercialBusinessLicense(
                tenant_id=tenant.id,
                site_id=site_west.id,
                building_id=building_w1.id,
                account_id=commercial_acc.id,
                business_id=demo_biz.id,
                authority_kind="STATE_AUTHORITY",
                license_type=lic_type,
                license_number=lic_no,
                issuing_authority=authority,
                issued_on=date(2026, 1, 1),
                effective_from=date(2026, 1, 1),
                expires_on=exp,
                commercial_document_id=seed_doc.id,
                verification_status="VERIFIED",
                verified_by_id=director_acc.id,
                verified_at=datetime(2026, 1, 10, tzinfo=UTC),
            ))
    else:
        existing_seed_doc = session.execute(
            select(CommercialDocument).where(
                CommercialDocument.business_id == demo_biz.id,
                CommercialDocument.original_name == "greenfit-permits-seed.pdf",
            )
        ).scalar_one_or_none()
        if existing_seed_doc is not None:
            if verified_private_path(storage_root, existing_seed_doc.storage_key, existing_seed_doc.sha256, existing_seed_doc.size_bytes) is None:
                write_private_bytes(storage_root, existing_seed_doc.storage_key, SEED_GREENFIT_PDF_BYTES)
                existing_seed_doc.size_bytes = len(SEED_GREENFIT_PDF_BYTES)
                existing_seed_doc.sha256 = hashlib.sha256(SEED_GREENFIT_PDF_BYTES).hexdigest()

    session.commit()
    print("Idempotent seed completed successfully!")


if __name__ == "__main__":
    settings = Settings()
    credentials = load_demo_seed_credentials(settings)
    db = Database(settings)
    try:
        with db.get_session() as s:
            seed_database(s, credentials, private_storage_path=settings.private_storage_path)
    finally:
        db.close()
