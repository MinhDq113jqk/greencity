"""Test exact meter digit parsing and the scoped photo preview with a model double."""

from base64 import b64decode
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
import json
import os
from uuid import UUID, uuid4

from PIL import Image, ImageDraw
import pytest
from sqlalchemy import select

from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import Meter, MeterReading
from app.models.unit import Unit
from app.services.local_assistant_client import LocalAssistantError
from app.services.meter_photo import MeterPhotoObservation, compare_meter_photo
from app.services.request_triage_vision import prepare_image_for_local_model
from auth_test_support import mint_session_token
from test_step1_fee_proration import concurrent_case
from test_steps4_5 import act, approve, controlled_case, create, record
from test_portal_workflows import post


@pytest.mark.parametrize(('display', 'red', 'expected'), [
    ('0001230410', '0410', '123.0410'),
    ('000000001', '0001', '0.0001'),
    ('00000', None, '0'),
    ('001235', '5', '123.5'),
    ('00321.7', '3217', '321.7'),
    ('00057.8', '57.8', '57.8'),
    ('999999999999999', None, None),
    ('012300001', '00001', None),
    ('0012345', '0', None),
    ('12345', '12345', None),
    ('123,45', None, None),
    ('12?4', None, None),
    (None, None, None),
])
def test_model_digits_require_an_exact_display(display, red, expected):
    value = MeterPhotoObservation(
        register=display, red_digits=red, unit=None, serial=None,
    ).value()
    assert value is None if expected is None else str(value) == expected


@pytest.mark.parametrize(('label', 'expected'), [
    ('m³', 'M3'), ('m3', 'M3'), (' m^3 ', 'M3'), ('kW·h', 'KWH'),
    ('litre', 'OTHER'), (None, None), ('null', None),
])
def test_unit_comes_from_the_label_in_the_photo(label, expected):
    observation = MeterPhotoObservation(register=None, red_digits=None, unit=label, serial=None)
    assert observation.observed_unit() == expected


@pytest.mark.parametrize(("register", "unit", "expected"), [
    ("000123.4 kWh", "kWh", "123.4"),
    ("000123.47 kW·h", "KWH", "123.47"),
    ("000123.4 m³", "m3", "123.4"),
    ("000123.4 kWh", "m³", None),
    ("000123.4 kWh", None, None),
    ("000123,4 kWh", "kWh", None),
    ("000123.4 kWh note", "kWh", None),
])
def test_register_suffix_must_agree_with_the_recognized_unit(register, unit, expected):
    observation = MeterPhotoObservation(register=register, red_digits="45", unit=unit, serial=None)
    value = observation.value()
    assert value is None if expected is None else str(value) == expected


def test_ocr_uses_visible_pixels_of_transparent_image():
    source = Image.new("RGBA", (160, 120), (0, 0, 0, 0))
    ImageDraw.Draw(source).rectangle((50, 35, 110, 85), fill=(0, 0, 0, 255))
    with BytesIO() as stream:
        source.save(stream, "PNG")
        prepared = prepare_image_for_local_model(stream.getvalue(), "image/png", max_edge=80)
    assert prepared is not None
    with Image.open(BytesIO(b64decode(prepared.split(",", 1)[1]))) as sent:
        assert sent.size == (80, 60)
        assert min(sent.getpixel((10, 10))) >= 245
        assert max(sent.getpixel((40, 30))) <= 10


@pytest.mark.skipif(os.getenv('GREENCITY_ISOLATED_SECURITY_TESTS') != '1', reason='Disposable PostgreSQL required')
def test_meter_picker_filters_before_paging_and_save_rejects_a_stale_assignment(controlled_case):
    case = controlled_case
    building, unit = case['building'], case['unit']
    headers = case['auth']['cskh']
    client = case['client']
    meter = create(case, '/operations/meters', {
        'building_id': str(building.id), 'unit_id': str(unit.id), 'code': 'Synthetic original',
        'serial': 'SYN-LONG-LIST', 'commodity': 'WATER', 'valid_from': '2025-01-01', 'baseline': '100',
    })
    meter_id = UUID(meter['id'])
    with case['database'].get_session() as session:
        target = Unit(building_id=building.id, unit_number='AI09-DEST', floor=1, area_m2=50, status='occupied')
        session.add(target)
        session.flush()
        source = session.get(Meter, meter_id)
        source.created_at = datetime(2025, 1, 1, tzinfo=UTC)
        outside = Building(site_id=case['site'].id, code='AI09-LONG', name='Synthetic other building')
        session.add(outside)
        session.flush()
        session.add_all(Meter(
            tenant_id=source.tenant_id, site_id=source.site_id, building_id=outside.id, account_id=source.account_id,
            code=f'SYN-LIST-{index:04d}', serial=f'SYN-LIST-{index:04d}', commodity='WATER',
            valid_from=source.valid_from, baseline=Decimal(0),
        ) for index in range(501))
        session.add(Meter(
            tenant_id=source.tenant_id, site_id=source.site_id, building_id=building.id, unit_id=unit.id,
            account_id=source.account_id, code='ZZ-REPLACED', serial='ZZ-REPLACED', commodity='WATER',
            valid_from=source.valid_from, baseline=Decimal(0), status='REPLACED',
        ))
        session.commit()

    path = '/api/v1/portal/operations/meters/reading-options'
    chosen = client.get(path, headers=headers, params={'building_id': str(building.id), 'unit_id': str(unit.id)})
    assert chosen.status_code == 200, chosen.text
    option, = chosen.json()['items']
    assert option['id'] == meter['id'] and option['version'] == 1
    assert client.get(path, headers=headers, params={'building_id': str(outside.id), 'unit_id': str(unit.id)}).status_code == 404
    page_2 = client.get(path, headers=headers, params={'building_id': str(outside.id), 'page': 2, 'page_size': 2}).json()
    assert [row['label'] for row in page_2['items']] == ['SYN-LIST-0002', 'SYN-LIST-0003'] and page_2['has_more']
    search = client.get(path, headers=headers, params={'building_id': str(building.id), 'q': 'long-list'}).json()
    assert search['items'] == [option]

    reading = create(case, '/operations/readings', {
        'meter_id': meter['id'], 'read_on': '2025-01-05', 'value': '110', 'evidence_reference': 'SYN-BEFORE-MOVE',
    })
    act(case, f"/operations/readings/{reading['id']}/actions", reading, 'VERIFY', 'checker')
    create(case, '/operations/meter-assignments', {
        'meter_id': meter['id'], 'unit_id': str(target.id), 'valid_from': '2025-01-05',
        'point': 'Synthetic destination', 'evidence_reference': 'SYN-TRANSFER-METER',
    })
    draft = {'meter_id': meter['id'], 'read_on': '2025-01-12', 'value': '125', 'evidence_reference': 'SYN-AFTER-MOVE',
             'expected_meter_version': option['version']}
    rejected = post(case, '/operations/readings', draft, 'cskh')
    assert rejected.status_code == 409 and rejected.json()['error']['code'] == 'ERR-METER-ASSIGNMENT-CHANGED'
    rejected_photo = client.post(f"/api/v1/ai/meters/{meter['id']}/read-photo",
        params={'building_id': str(building.id), 'read_on': draft['read_on'], 'expected_meter_version': 1}, headers=headers)
    assert rejected_photo.status_code == 409 and rejected_photo.json()['error']['code'] == 'ERR-METER-ASSIGNMENT-CHANGED'
    with case['database'].get_session() as session:
        assert len(session.scalars(select(MeterReading).where(MeterReading.meter_id == meter_id)).all()) == 1
        meter_row = session.get(Meter, meter_id)
        observation = MeterPhotoObservation(register='0001250', red_digits=None, unit='m³', serial=meter_row.serial)
        checked = compare_meter_photo(session, meter_row, date(2025, 1, 12), date(2025, 1, 20), observation)
        assert checked.status == 'NEEDS_RECHECK' and checked.warnings == ['DECIMAL_UNCERTAIN']
    accepted = create(case, '/operations/readings', {**draft, 'expected_meter_version': 2})
    assert accepted['unit_id'] == str(target.id)


@pytest.mark.skipif(os.getenv('GREENCITY_ISOLATED_SECURITY_TESTS') != '1', reason='Disposable PostgreSQL required')
def test_meter_photo_is_scoped_and_only_suggests_values(controlled_case, monkeypatch):
    case = controlled_case
    client = case['client']
    building_id = str(case['building'].id)
    with case['database'].get_session() as session:
        outside = Building(site_id=case['site'].id, code='AI09-OUT', name='Synthetic restricted building')
        session.add(outside)
        session.flush()
        restricted = {}
        for role, grant_building in [('accountant', None), ('technical_lead', outside.id)]:
            account = Account(
                tenant_id=case['tenant'].id, username=f'ai09_{role}_{uuid4().hex}',
                full_name='Synthetic role check', hashed_password='token-only-test-account',
            )
            session.add(account)
            session.flush()
            session.add(AccountRole(account_id=account.id, role=role, site_id=case['site'].id, building_id=grant_building))
            restricted[role] = account.id
        session.commit()
    headers = dict(case['auth'])
    for role, account_id in restricted.items():
        token = mint_session_token(case['database'], account_id, case['settings'].auth_secret(),
                                   claims={'active_site_id': str(case['site'].id)})
        headers[role] = {'Authorization': 'Bearer ' + token}
    meter = create(case, '/operations/meters', {
        'building_id': building_id, 'unit_id': str(case['unit'].id),
        'code': 'Synthetic meter', 'serial': uuid4().hex, 'commodity': 'WATER',
        'valid_from': '2025-01-01', 'baseline': '100',
    })
    reading = create(case, '/operations/readings', {
        'meter_id': meter['id'], 'read_on': '2025-01-05', 'value': '110', 'evidence_reference': 'SYN-PHOTO-READ',
    })
    photo = BytesIO()
    with Image.new('RGB', (240, 100), 'white') as image:
        ImageDraw.Draw(image).text((20, 35), '000112 0370', fill='black')
        image.save(photo, format='PNG')
    image_bytes = photo.getvalue()

    class VisionDouble:
        calls = 0
        display = '0001120370'
        red = '0370'
        unit = None
        serial = None
        unavailable = False
        disable_during_read = False

        async def generate_content(self, prompt, *, schema_name, images, **kwargs):
            assert schema_name == 'meter_photo_observation' and prompt
            assert len(images) == 1 and images[0].startswith('data:image/jpeg;base64,')
            self.calls += 1
            if self.unavailable:
                raise LocalAssistantError('Test service unavailable')
            if self.disable_during_read:
                case['settings'].ai_meter_ocr_enabled = False
            return json.dumps({
                'register': self.display, 'red_digits': self.red,
                'unit': self.unit, 'serial': self.serial,
            })

    fake = VisionDouble()
    monkeypatch.setattr(client.app.state, 'local_assistant_client', fake, raising=False)
    monkeypatch.setattr(case['settings'], 'ai_meter_ocr_enabled', False)

    def read(*, actor='cskh', meter_id=meter['id'], building=building_id, read_on='2025-01-12',
             unit_id=None, mime='image/png', content=image_bytes):
        params = {'read_on': read_on, 'building_id': building}
        if unit_id is not None:
            params['unit_id'] = str(unit_id)
        return client.post(f'/api/v1/ai/meters/{meter_id}/read-photo',
                           params=params, content=content,
                           headers={**headers[actor], 'Content-Type': mime})

    def enabled_in_catalog(actor):
        items = client.get('/api/v1/portal/control/catalog', headers=headers[actor]).json()['items']
        return next(item for item in items if item['kind'] == 'readings')['can_read_meter_photo']

    assert not enabled_in_catalog('checker')
    assert read().status_code == 503 and fake.calls == 0
    monkeypatch.setattr(case['settings'], 'ai_meter_ocr_enabled', True)
    assert enabled_in_catalog('checker') and not enabled_in_catalog('accountant')
    assert read(actor='accountant').status_code == 403
    assert read(actor='resident').status_code == 403
    assert read(actor='technical_lead').status_code == 404
    assert read(meter_id=uuid4()).status_code == 404
    assert read(building=uuid4()).status_code == 404
    other_unit = uuid4()
    assert read(unit_id=other_unit).json()['error']['code'] == 'ERR-METER-UNIT'
    outside_reading = post(case, '/operations/readings', {
        'meter_id': meter['id'], 'unit_id': str(other_unit), 'read_on': '2025-01-12',
        'value': '112.0400', 'evidence_reference': 'SYN-PHOTO-OUTSIDE-UNIT',
    }, 'cskh')
    assert outside_reading.status_code == 409 and outside_reading.json()['error']['code'] == 'ERR-METER-UNIT'
    options = client.get('/api/v1/portal/operations/options', headers=headers['checker']).json()
    option = next(option for option in options['operational_meters'] if option['id'] == meter['id'])
    assert (option['unit_id'], option['status'], option['serial']) == (str(case['unit'].id), 'ACTIVE', meter['serial'])
    assert read(mime='application/pdf').status_code == 415
    assert read(content=b'invalid PNG').status_code == 422
    assert read(content=b'x' * (5 * 1024 * 1024 + 1)).status_code == 413
    assert fake.calls == 0
    waiting = read().json()
    assert waiting['status'] == 'NEEDS_RECHECK' and waiting['warnings'] == ['PREVIOUS_UNVERIFIED']

    reading = act(case, f"/operations/readings/{reading['id']}/actions", reading, 'VERIFY', 'checker')
    approve(case, record(case, 'METER_CORRECTION', {
        'reading_id': reading['id'], 'corrected_value': '112.0310', 'evidence_reference': 'SYN-PHOTO-CORRECTION',
    }))
    with case['database'].get_session() as session:
        corrected_version = session.get(MeterReading, UUID(reading['id'])).version
    fake.display = '000112.0370 m³'
    fake.unit, fake.serial = 'm³', f" {meter['serial'].upper()} "
    response = read(unit_id=case['unit'].id)
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'private, no-store'
    result = response.json()
    assert (result['meter_id'], result['read_on'], result['status'], result['value']) == (
        meter['id'], '2025-01-12', 'SUGGESTION', '112.0370',
    )
    assert result['reference_value'] == '112.0310' and result['previous_read_on'] == '2025-01-05'
    assert result['observed_unit'] == 'M3' and result['observed_serial'] == meter['serial'].upper()
    fake.display = '0001120370'
    fake.unit, fake.serial = 'kWh', 'SYN-WRONG-SERIAL'
    wrong_photo = read().json()
    assert wrong_photo['status'] == 'NEEDS_RECHECK'
    assert wrong_photo['warnings'] == ['UNIT_MISMATCH', 'SERIAL_MISMATCH']
    assert (wrong_photo['observed_unit'], wrong_photo['observed_serial']) == ('KWH', 'SYN-WRONG-SERIAL')
    fake.unit = fake.serial = None
    assert read(read_on='2025-01-05').json()['warnings'] == ['READING_DATE']
    fake.display, fake.red = '0001120300', '0300'
    assert read().json()['warnings'] == ['BELOW_REFERENCE']
    fake.display = fake.red = None
    unreadable = read().json()
    assert unreadable['status'] == 'UNREADABLE' and unreadable['value'] is None
    fake.unavailable = True
    assert read().status_code == 503
    with case['database'].get_session() as session:
        rows = session.scalars(select(MeterReading).where(MeterReading.meter_id == UUID(meter['id']))).all()
        assert len(rows) == 1
        assert (rows[0].status, rows[0].value, rows[0].version) == ('VERIFIED', Decimal('112.0310'), corrected_version)

    replacement = approve(case, record(case, 'METER_REPLACEMENT', {
        'meter_id': meter['id'], 'changed_on': '2025-01-10', 'final_value': '115', 'new_code': uuid4().hex,
        'new_serial': uuid4().hex, 'new_baseline': '0.5', 'evidence_reference': 'SYN-PHOTO-REPLACEMENT',
    }))
    fake.display, fake.red, fake.unavailable = '00005250', '5250', False
    new_meter = read(meter_id=replacement['data']['new_meter_id']).json()
    assert new_meter['status'] == 'SUGGESTION' and new_meter['value'] == '0.5250'
    assert Decimal(new_meter['reference_value']) == Decimal('0.5') and new_meter['previous_read_on'] is None
    assert read().status_code == 409
    fake.disable_during_read = True
    interrupted = read(actor='checker', meter_id=replacement['data']['new_meter_id'])
    assert interrupted.status_code == 503
    assert interrupted.json()['error']['code'] == 'ERR-METER-PHOTO-DISABLED'
