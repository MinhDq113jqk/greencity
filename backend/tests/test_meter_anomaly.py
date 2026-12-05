"""Synthetic evaluations of consumption warnings and the scoped read-only endpoint."""

import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import MeterReading
from app.models.unit import Unit
from app.services.meter_anomaly import assess_consumption
from auth_test_support import mint_session_token
from test_sad_extensions import endpoint
from test_step1_fee_proration import concurrent_case
from test_steps4_5 import act, approve, controlled_case, create, record
from test_portal_workflows import action, post


@pytest.mark.parametrize('current, days, samples, status, reason, count', [
    ('20', 30, [(30, '20')] * 6, 'WITHIN_RANGE', 'NO_SPIKE', 6),
    ('24.99', 30, [(30, '20')] * 6, 'WITHIN_RANGE', 'NO_SPIKE', 6),
    ('25', 30, [(30, '20')] * 6, 'HIGH_CONSUMPTION', 'SPIKE', 6),
    ('30', 30, [(30, value) for value in ('10', '15', '20', '20', '25', '30')], 'WITHIN_RANGE', 'NO_SPIKE', 6),
    ('50', 30, [(30, value) for value in ('10', '15', '20', '20', '25', '30')], 'HIGH_CONSUMPTION', 'SPIKE', 6),
    ('0', 30, [(30, '0')] * 6, 'WITHIN_RANGE', 'ZERO_BASELINE_BELOW_MINIMUM', 6),
    ('50', 30, [(30, '20')] * 5 + [(10, '7')], 'INSUFFICIENT_HISTORY', 'TOO_FEW_PERIODS', 5),
    ('30', 30, [(25, '25'), (35, '35')] * 3, 'WITHIN_RANGE', 'NO_SPIKE', 6),
])
def test_comparable_meter_periods(current, days, samples, status, reason, count):
    result = assess_consumption('WATER', Decimal(current), days, [(length, Decimal(value)) for length, value in samples],
                                minimum_increase_per_30_days=Decimal('1'))
    assert (result.status, result.reason, result.compared_periods) == (status, reason, count)


@pytest.mark.parametrize('commodity, days, baseline, current, minimum, status, reason', [
    ('WATER', 30, '0.0001', '0.0002', '1', 'WITHIN_RANGE', 'NO_SPIKE'),
    ('WATER', 30, '0', '0.9999', '1', 'WITHIN_RANGE', 'ZERO_BASELINE_BELOW_MINIMUM'),
    ('WATER', 30, '0', '1', '1', 'HIGH_CONSUMPTION', 'ZERO_BASELINE_SPIKE'),
    ('WATER', 30, '0', '200', '1', 'HIGH_CONSUMPTION', 'ZERO_BASELINE_SPIKE'),
    ('WATER', 15, '0', '0.5', '1', 'HIGH_CONSUMPTION', 'ZERO_BASELINE_SPIKE'),
    ('WATER', 60, '0', '1.9999', '1', 'WITHIN_RANGE', 'ZERO_BASELINE_BELOW_MINIMUM'),
    ('ELECTRICITY', 30, '4', '13.9999', '10', 'WITHIN_RANGE', 'NO_SPIKE'),
    ('ELECTRICITY', 30, '4', '14', '10', 'HIGH_CONSUMPTION', 'SPIKE'),
    ('ELECTRICITY', 30, '0', '10', '10', 'HIGH_CONSUMPTION', 'ZERO_BASELINE_SPIKE'),
])
def test_absolute_minimum_and_zero_baseline(commodity, days, baseline, current, minimum, status, reason):
    result = assess_consumption(commodity, Decimal(current), days, [(days, Decimal(baseline))] * 6,
                                minimum_increase_per_30_days=Decimal(minimum))
    assert (result.status, result.reason, result.minimum_increase_per_30_days) == (status, reason, Decimal(minimum))
    if baseline == '0':
        assert result.increase_percent is None and result.typical_consumption == 0


@pytest.mark.skipif(os.getenv('GREENCITY_ISOLATED_SECURITY_TESTS') != '1', reason='Disposable PostgreSQL only')
def test_manual_and_imported_readings_share_advisory_and_replacement_has_no_history(controlled_case, monkeypatch):
    case = controlled_case
    client = case['client']
    start = date(2025, 1, 1)
    prefix = '/operations/readings'
    meter = create(case, '/operations/meters', {
        'building_id': str(case['building'].id), 'unit_id': str(case['unit'].id), 'code': 'Synthetic meter',
        'serial': uuid4().hex, 'commodity': 'WATER', 'baseline': '100', 'valid_from': start.isoformat(),
    })

    def row_body(index, value, meter_id=meter['id']):
        return {'meter_id': meter_id, 'read_on': (start + timedelta(days=30 * index)).isoformat(),
                'value': str(value), 'evidence_reference': 'SYN-METER-ASSESSMENT'}

    def evaluation(identifier, actor='accountant'):
        return client.get(f'/api/v1/portal{prefix}/{identifier}/consumption-assessment', headers=case['auth'][actor])

    def verify(row, data=None):
        return act(case, f'{prefix}/{row["id"]}/actions', row, 'VERIFY', 'checker', data)

    for index in range(7):
        verify(create(case, prefix, row_body(index, 120 + 20 * index)))
    reading = create(case, prefix, row_body(7, 285))
    catalog = '/api/v1/portal/control/catalog'
    assert not next(item for item in client.get(catalog, headers=case['auth']['accountant']).json()['items']
                    if item['kind'] == 'readings')['can_assess_consumption']
    assert evaluation(reading['id']).status_code == 503
    monkeypatch.setattr(case['settings'], 'ai_anomaly_enabled', True)
    assert next(item for item in client.get(catalog, headers=case['auth']['accountant']).json()['items']
                if item['kind'] == 'readings')['can_assess_consumption']
    assert evaluation(reading['id'], 'resident').status_code == 403
    assert evaluation(uuid4()).status_code == 404

    result = evaluation(reading['id'])
    assert result.status_code == 200, result.text
    assert result.headers['cache-control'] == 'private, no-store'
    assessed = result.json()
    assert assessed['status'] == 'HIGH_CONSUMPTION'
    assert (assessed['compared_periods'], assessed['period_days']) == (6, 30)
    assert Decimal(assessed['typical_consumption']) == Decimal('20')
    assert Decimal(assessed['increase_percent']) == Decimal('125')
    assert Decimal(assessed['minimum_increase_per_30_days']) == Decimal('1')
    assert evaluation(reading['id']).json() == assessed
    with monkeypatch.context() as custom_threshold:
        custom_threshold.setattr(case['settings'], 'ai_anomaly_min_water_m3_per_30_days', Decimal('26'))
        assert evaluation(reading['id']).json()['status'] == 'WITHIN_RANGE'
    # The advisory has not written the original flag or verified the reading.
    current = next(item for item in client.get(f'/api/v1/portal{prefix}', headers=case['auth']['accountant']).json()['items']
                   if item['id'] == reading['id'])
    assert current['status'] == 'SUBMITTED' and current['version'] == reading['version'] and not current['anomaly']
    verify(reading)

    correction = record(case, 'METER_CORRECTION', {
        'reading_id': reading['id'], 'corrected_value': '264', 'evidence_reference': 'SYN-ASSESS-CORRECT',
    })
    assert evaluation(reading['id']).json() == assessed
    approve(case, correction)
    corrected = evaluation(reading['id']).json()
    assert corrected['status'] == 'WITHIN_RANGE'
    assert Decimal(corrected['consumption']) == Decimal('24')

    integration = endpoint(case, 'METER')
    import_path = f'/control/integrations/{integration["id"]}/readings'
    received = post(case, import_path, {**row_body(8, 345), 'external_id': 'SYN-ASSESS-IMPORT'}, 'cskh')
    assert received.status_code == 200, received.text
    imported_id = received.json()['result']['reading_id']
    assert evaluation(imported_id).json()['status'] == 'HIGH_CONSUMPTION'
    incoming = next(item for item in client.get(f'/api/v1/portal{prefix}', headers=case['auth']['accountant']).json()['items']
                    if item['id'] == imported_id)
    assert incoming['status'] == 'SUBMITTED' and incoming['anomaly']
    missing_resolution = action(case, f'{prefix}/{imported_id}/actions', incoming, 'VERIFY', 'checker')
    assert missing_resolution.status_code == 422
    assert missing_resolution.json()['error']['code'] == 'ERR-METER-ANOMALY'
    verify(incoming, {'anomaly_resolution': 'Đã đối chiếu chỉ số và chứng từ giả lập.'})

    replacement_day = start + timedelta(days=30 * 8 + 1)
    replacement = approve(case, record(case, 'METER_REPLACEMENT', {
        'meter_id': meter['id'], 'changed_on': replacement_day.isoformat(), 'final_value': '345',
        'new_code': 'Synthetic replacement', 'new_serial': uuid4().hex, 'new_baseline': '0',
        'evidence_reference': 'SYN-ASSESS-REPLACE',
    }))
    new_reading = create(case, prefix, row_body(9, 30, replacement['data']['new_meter_id']))
    assert evaluation(new_reading['id']).json()['reason'] == 'NO_PREVIOUS_READING'


@pytest.mark.skipif(os.getenv('GREENCITY_ISOLATED_SECURITY_TESTS') != '1', reason='Disposable PostgreSQL only')
def test_reading_pages_filter_before_limiting_and_show_historical_location(controlled_case, monkeypatch):
    case = controlled_case
    prefix = '/operations/readings'
    with case['database'].get_session() as session:
        other_building = Building(site_id=case['site'].id, code='B2', name='Tòa B giả lập')
        sibling = Unit(building_id=case['building'].id, unit_number='0102', floor=1, area_m2=50, status='occupied')
        scoped_staff = Account(tenant_id=case['tenant'].id, username='meter_scope_' + uuid4().hex,
                               full_name='Synthetic meter reviewer', hashed_password='token-only-test-account')
        session.add_all([other_building, sibling, scoped_staff]); session.flush()
        session.add(AccountRole(account_id=scoped_staff.id, site_id=case['site'].id,
                                building_id=case['building'].id, role='accountant'))
        session.commit()

    start = date(2025, 1, 1)

    def meter_for(building, unit, point, commodity='WATER'):
        return create(case, '/operations/meters', {'building_id': str(building.id), 'unit_id': str(unit.id) if unit else None,
                      'code': point, 'serial': uuid4().hex, 'commodity': commodity, 'baseline': '0', 'valid_from': start.isoformat()})

    meter = meter_for(case['building'], case['unit'], 'Điểm lắp trước')
    sibling_meter = meter_for(case['building'], sibling, 'Điểm lắp căn kế bên')
    busy_meter = meter_for(other_building, None, 'Tủ điện khu chung', 'ELECTRICITY')

    def saved_reading(source, index, *, is_newer=False):
        return MeterReading(
            tenant_id=case['tenant'].id, site_id=case['site'].id, account_id=case['maker'].id,
            building_id=UUID(source['building_id']), unit_id=UUID(source['unit_id']) if source['unit_id'] else None,
            meter_id=UUID(source['id']), read_on=start + timedelta(days=index),
            created_at=datetime(2025, 11 if is_newer else 1, 1, tzinfo=UTC) + timedelta(hours=index),
            value=Decimal(index + 1), consumption=Decimal(1), evidence_reference='SYN-LIST', status='VERIFIED',
        )

    previous_location = saved_reading(meter, 1)
    sibling_reading = saved_reading(sibling_meter, 1)
    other_recent = [saved_reading(busy_meter, index, is_newer=True) for index in range(201)]
    with case['database'].get_session() as session:
        session.add_all([previous_location, sibling_reading, *other_recent]); session.commit()

    # The verified boundary still describes the point where the reading was taken.
    assigned = post(case, '/operations/meter-assignments', {
        'meter_id': meter['id'], 'unit_id': str(case['unit'].id), 'point': 'Điểm lắp mới',
        'valid_from': previous_location.read_on.isoformat(), 'evidence_reference': 'SYN-MOVE',
    }, 'cskh')
    assert assigned.status_code == 201, assigned.text
    next_location = saved_reading(meter, 2)
    with case['database'].get_session() as session:
        session.add(next_location); session.commit()

    path = f'/api/v1/portal{prefix}'
    scoped_headers = {'Authorization': 'Bearer ' + mint_session_token(case['database'], scoped_staff.id,
                      case['settings'].auth_secret(), claims={'active_site_id': str(case['site'].id)})}
    admin_headers = case['auth']['cskh']
    unfiltered = case['client'].get(path, headers=admin_headers).json()
    assert len(unfiltered['items']) == 200 and unfiltered['total'] == 204
    assert {row['building_id'] for row in unfiltered['items']} == {str(other_building.id)}
    assert unfiltered['items'][0]['meter_point'] == 'Tủ điện khu chung'

    filters = {'building_id': str(case['building'].id), 'unit_id': str(case['unit'].id), 'page_size': 1}
    for index, reading, location in [(1, next_location, 'Điểm lắp mới'), (2, previous_location, 'Điểm lắp trước')]:
        response = case['client'].get(path, params={**filters, 'page': index}, headers=admin_headers)
        assert response.status_code == 200, response.text
        result = response.json()
        assert (result['page'], result['total'], result['has_more']) == (index, 2, index == 1)
        row, = result['items']
        assert (row['id'], row['meter_code'], row['meter_point'], row['unit_number'], row['building_name']) == (
            str(reading.id), meter['code'], location, case['unit'].unit_number, case['building'].name)

    for name, value in [('building_id', other_building.id), ('unit_id', uuid4())]:
        response = case['client'].get(path, params={name: str(value)}, headers=scoped_headers)
        assert response.status_code == 404
    assert case['client'].get(path, params={'page_size': 201}, headers=admin_headers).status_code == 422
    assert case['client'].get(path, headers=scoped_headers).json()['total'] == 3

    monkeypatch.setattr(case['settings'], 'ai_anomaly_enabled', True)
    result = case['client'].get(f'{path}/{other_recent[-1].id}/consumption-assessment', headers=admin_headers).json()
    assert result['status'] == 'WITHIN_RANGE'
    assert Decimal(result['minimum_increase_per_30_days']) == Decimal('10')
