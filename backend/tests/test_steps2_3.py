"""SAD steps 2/3: committed synthetic fixtures, independent actors and DB assertions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile
from uuid import UUID, uuid4
import os
import secrets
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from app.models.account import Account, AccountRole
from app.models.billing import AccountingPeriod, ArLedgerEntry, BillingAccount, BillingInvoice, BillingInvoiceItem, BillingRun, Payment, PaymentAllocation, OverpaymentCredit
from app.models.building import Building
from app.models.financial_control import BillingReview, FinanceCommand, AllocationReversal
from app.models.person import Person, UnitPersonRelationship
from app.models.property import LeaseContract, UnitProfileEpisode, PersonMerge
from app.models.resident_portal import PortalDeposit, LiabilityEpisode, PortalDossierEvent, PortalDossier, ResidentDelegation
from app.models.unit import Unit
from app.services import vnpay
from auth_test_support import mint_session_token
from test_step1_fee_proration import concurrent_case
from test_portal_workflows import post, action
from test_r4_billing_issue_integration import _policy
from test_resident_registration_integration import ROOT as REGISTRATIONS, PASSWORD, applicant, activate, decide, delivery, expect

pytestmark=pytest.mark.skipif(os.getenv('GREENCITY_ISOLATED_SECURITY_TESTS')!='1',reason='Disposable PostgreSQL required')


@pytest.fixture
def controlled_case(concurrent_case,monkeypatch):
    monkeypatch.setattr('app.services.property.business_date',lambda:date(2026,10,9))
    case=concurrent_case
    with case['database'].get_session() as session:
        maker=session.scalar(select(Account).join(AccountRole,AccountRole.account_id==Account.id).where(
            Account.tenant_id==case['tenant'].id,AccountRole.role=='accountant'))
        owner=session.scalar(select(Person).join(UnitPersonRelationship,UnitPersonRelationship.person_id==Person.id).where(UnitPersonRelationship.unit_id==case['unit'].id))
        payer=Person(tenant_id=case['tenant'].id,full_name='Synthetic lessee',phone_masked='***',email_masked='***')
        checker=Account(tenant_id=case['tenant'].id,username='check_'+uuid4().hex,full_name='Synthetic checker',hashed_password='token-only-test-account')
        content_director = Account(tenant_id=case['tenant'].id, username='review_'+uuid4().hex,
                                   full_name='Synthetic content director', hashed_password='token-only-test-account')
        session.add_all([payer,checker,content_director]);session.flush()
        session.add_all([
            AccountRole(account_id=checker.id, site_id=case['site'].id, role='admin', building_id=None),
            AccountRole(account_id=maker.id, site_id=case['site'].id, role='cskh', building_id=case['building'].id),
            AccountRole(account_id=content_director.id, site_id=case['site'].id, role='director', building_id=None),
        ]);session.commit()
    case['auth']['checker']={'Authorization':'Bearer '+mint_session_token(case['database'],checker.id,case['settings'].auth_secret(),claims={'active_site_id':str(case['site'].id)})}
    case['auth']['content_director'] = {'Authorization': 'Bearer ' + mint_session_token(
        case['database'], content_director.id, case['settings'].auth_secret(), claims={'active_site_id': str(case['site'].id)})}
    return {**case,'owner':owner,'payer':payer,'checker':checker,'maker':maker}


def dossier(case,kind,data,start='2026-09-01',end=None,actor='resident'):
    body={'unit_id':str(case['unit'].id),'kind':kind,'title':'Synthetic '+kind,'data':data,'valid_from':start,'valid_to':end}
    if actor!='resident':body['person_id']=str(case['owner'].id)
    r=post(case,'/dossiers',body,actor);assert r.status_code==201,r.text
    row=r.json()
    proof=case['client'].post('/api/v1/portal/documents',params={'unit_id':str(case['unit'].id),'dossier_id':row['id'],'title':'Synthetic evidence'},content=b'%PDF-1.4\nsynthetic\n%%EOF',headers={**case['auth'][actor],'Idempotency-Key':uuid4().hex,'Content-Type':'application/pdf','X-File-Name':'proof.pdf'})
    assert proof.status_code==201,proof.text
    return row


def approve_dossier(case,row):
    r=action(case,f"/dossiers/{row['id']}/actions",row,'APPROVE','checker');assert r.status_code==200,r.text
    return r.json()


def draft(case,rate=100):
    policy=_policy(case,effective_from='2025-01-01',rate=rate)
    r=case['client'].post('/api/v1/billing/runs',json={'accounting_period_id':str(case['period'].id),'fee_policy_version_id':policy['versions'][0]['id'],'run_key':uuid4().hex},headers={**case['auth']['accountant'],'Idempotency-Key':uuid4().hex})
    assert r.status_code==201,r.text
    assert r.json()['status']=='REVIEW',r.json()
    reviews=case['client'].get('/api/v1/portal/finance/reviews',headers=case['auth']['accountant']).json()['items']
    return next(v for v in reviews if v['billing_run_id']==r.json()['id'])


def next_action(case,resource,row,verb,actor='accountant',data=None,key=None):
    r=action(case,f"/finance/{resource}/{row['id']}/actions",row,verb,actor,data,key)
    assert r.status_code==200,r.text
    return r.json()


def issue(case,row):
    row=next_action(case,'reviews',row,'SUBMIT')
    row=next_action(case,'reviews',row,'APPROVE','checker')
    return next_action(case,'reviews',row,'ISSUE')


def finance(case,kind,target,amount=0,data=None,period=None):
    body={'kind':kind,'target_id':str(target),'period_id':str(period or case['period'].id),'amount_vnd':amount,'reason':'Synthetic decision','evidence_reference':'SYN-PROOF','data':data or {}}
    preview=post(case,'/finance/commands/preview',body,'accountant');assert preview.status_code==200,preview.text
    r=post(case,'/finance/commands',{**body,'expected_hash':preview.json()['calculation_hash']},'accountant');assert r.status_code==201,r.text
    return r.json()


def execute(case,row):
    row=next_action(case,'commands',row,'SUBMIT')
    row=next_action(case,'commands',row,'APPROVE','checker')
    return next_action(case,'commands',row,'EXECUTE',data={'execution_reference':'SYN-'+row['id']})


def payment(case,amount,source='BANK_TRANSFER'):
    r=case['client'].post('/api/v1/billing/payments',json={'billing_account_id':str(case['billing_account'].id),'accounting_period_id':str(case['period'].id),'payment_source':source,'source_reference':uuid4().hex,'receipt_number':uuid4().hex,'amount_vnd':amount,'received_at':'2026-09-15T00:00:00Z'},headers={**case['auth']['accountant'],'Idempotency-Key':uuid4().hex})
    assert r.status_code==201,r.text
    return r.json()


def test_lease_revisions_do_not_change_residence_or_liability(controlled_case):
    c=controlled_case
    row=dossier(c,'LEASE',{'target_person_id':str(c['payer'].id),'contract_reference':'SYN-LEASE'},end='2026-10-01')
    approve_dossier(c,row)
    with c['database'].get_session() as s:
        contract=s.scalar(select(LeaseContract).where(LeaseContract.unit_id==c['unit'].id))
        assert s.scalar(select(func.count()).select_from(UnitPersonRelationship).where(UnitPersonRelationship.unit_id==c['unit'].id))==1
        assert not s.scalar(select(LiabilityEpisode.id).where(LiabilityEpisode.unit_id==c['unit'].id))
    amend=dossier(c,'LEASE_AMEND',{'lease_id':str(contract.id),'contract_reference':'SYN-ANNEX','terms':{'rent':'synthetic'}},start='2026-09-15',end='2026-10-01')
    approve_dossier(c,amend)
    with c['database'].get_session() as s:
        contracts=s.scalars(select(LeaseContract).where(LeaseContract.unit_id==c['unit'].id).order_by(LeaseContract.valid_from)).all()
        assert contracts[0].valid_to==date(2026,10,1) and contracts[0].status=='SUPERSEDED'
        assert contracts[1].previous_id==contract.id
    renew=dossier(c,'LEASE_RENEW',{'lease_id':str(contracts[1].id),'contract_reference':'SYN-RENEW'},start='2026-10-01',end='2027-01-01')
    approve_dossier(c,renew)
    with c['database'].get_session() as s:
        last=s.scalar(select(LeaseContract).where(LeaseContract.unit_id==c['unit'].id,LeaseContract.status=='ACTIVE'))
    end=dossier(c,'LEASE_TERMINATE',{'lease_id':str(last.id),'evidence_reference':'SYN-END'},start='2026-12-01')
    approve_dossier(c,end)
    with c['database'].get_session() as s:
        assert s.get(LeaseContract,last.id).terminated_on==date(2026,12,1)
        assert s.scalar(select(func.count()).select_from(UnitPersonRelationship).where(UnitPersonRelationship.unit_id==c['unit'].id))==1


def test_profile_and_liability_effective_dates_freeze_invoice(controlled_case):
    c=controlled_case
    approve_dossier(c,dossier(c,'UNIT_PROFILE',{'area_m2':'80.25','net_area_m2':'75.00','evidence_reference':'SYN-AREA'},start='2026-09-16'))
    approve_dossier(c,dossier(c,'LIABILITY_CHANGE',{'liable_person_id':str(c['owner'].id),'evidence_reference':'SYN-OWNER'},start='2025-01-01'))
    approve_dossier(c,dossier(c,'LIABILITY_CHANGE',{'liable_person_id':str(c['payer'].id),'evidence_reference':'SYN-PAYER'},start='2026-09-16'))
    row=draft(c,rate=10000)
    assert row['snapshot']['invoices'][0]['total_vnd']==651250
    assert len(row['snapshot']['invoices'][0]['responsibility']['episodes'])==2
    issued=issue(c,row)
    with c['database'].get_session() as s:
        invoice=s.get(BillingInvoice,UUID(issued['issued_invoice_ids'][0]))
        assert invoice.responsibility_snapshot['episodes'][1]['person_id']==str(c['payer'].id)
        with pytest.raises(DBAPIError),s.begin_nested():
            s.execute(text("UPDATE greencity.billing_invoices SET responsibility_snapshot='{}' WHERE id=:id"),{'id':invoice.id})
    old=dossier(c,'UNIT_PROFILE',{'area_m2':'90','evidence_reference':'SYN-AREA'},start='2026-09-20')
    assert action(c,f"/dossiers/{old['id']}/actions",old,'APPROVE','checker').status_code==409


def test_draft_no_debt_checker_staleness_and_atomic_issue(controlled_case):
    c=controlled_case;row=draft(c)
    with c['database'].get_session() as s:
        assert not s.scalar(select(BillingInvoice.id).where(BillingInvoice.billing_account_id==c['billing_account'].id))
        assert not s.scalar(select(ArLedgerEntry.id).where(ArLedgerEntry.billing_account_id==c['billing_account'].id))
    row=next_action(c,'reviews',row,'SUBMIT')
    assert action(c,f"/finance/reviews/{row['id']}/actions",row,'APPROVE','accountant').status_code==403
    row=next_action(c,'reviews',row,'APPROVE','checker')
    with c['database'].get_session() as s:
        unit=s.get(__import__('app.models.unit',fromlist=['Unit']).Unit,c['unit'].id);unit.area_m2=51;unit.version+=1;s.commit()
    assert action(c,f"/finance/reviews/{row['id']}/actions",row,'ISSUE','accountant').status_code==409
    row=next_action(c,'reviews',row,'REFRESH')
    row=next_action(c,'reviews',row,'SUBMIT');row=next_action(c,'reviews',row,'APPROVE','checker')
    key=uuid4().hex
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _: action(c,f"/finance/reviews/{row['id']}/actions",row,'ISSUE','accountant',key=key),range(2)))
    assert [r.status_code for r in results]==[200,200]
    assert results[0].json()['issued_invoice_ids']==results[1].json()['issued_invoice_ids']
    with c['database'].get_session() as s:
        assert s.scalar(select(func.count()).select_from(BillingInvoice).where(BillingInvoice.billing_account_id==c['billing_account'].id))==1


def test_deposit_decision_then_execution_and_replay(controlled_case):
    c=controlled_case
    with c['database'].get_session() as s:
        deposit=PortalDeposit(tenant_id=c['tenant'].id,site_id=c['site'].id,building_id=c['building'].id,unit_id=c['unit'].id,account_id=c['checker'].id,source_kind='RENOVATION',source_id=uuid4(),required_vnd=1000,balance_vnd=1000,refundable_vnd=0,status='HELD')
        s.add(deposit);s.commit()
    assert post(c,f'/deposits/{deposit.id}/actions',{'action':'RELEASE','amount_vnd':300,'reference':'SYN-RELEASE','reason':'Synthetic','expected_version':1},'accountant').status_code==409
    row=finance(c,'DEPOSIT_RELEASE',deposit.id,400)
    row=next_action(c,'commands',row,'SUBMIT');row=next_action(c,'commands',row,'APPROVE','checker')
    with c['database'].get_session() as s:assert s.get(PortalDeposit,deposit.id).refundable_vnd==0
    row=next_action(c,'commands',row,'EXECUTE',data={'execution_reference':'SYN-REL'})
    refund=finance(c,'DEPOSIT_REFUND',deposit.id,400);execute(c,refund)
    with c['database'].get_session() as s:
        d=s.get(PortalDeposit,deposit.id);assert (d.balance_vnd,d.refundable_vnd)==(600,0)


def test_counter_lookup_requires_exact_code_and_building_scope(controlled_case, monkeypatch):
    c = controlled_case
    monkeypatch.setattr('app.api.financial_control.business_date', lambda: c['period'].period_start)
    with c['database'].get_session() as session:
        building = Building(site_id=c['site'].id, code='B2', name='Synthetic second building')
        accountant = Account(tenant_id=c['tenant'].id, username='counter_scope_' + uuid4().hex,
            full_name='Synthetic scoped accountant', hashed_password='token-only-test-account')
        session.add_all((building, accountant))
        session.flush()
        unit = Unit(building_id=building.id, unit_number=c['unit'].unit_number, floor=1, area_m2=50, status='occupied')
        session.add(unit)
        session.flush()
        other = BillingAccount(tenant_id=c['tenant'].id, site_id=c['site'].id, building_id=building.id,
            unit_id=unit.id, account_number='SYN-OTHER', opened_on=date(2025, 1, 1))
        session.add_all((other, AccountRole(account_id=accountant.id, role='accountant', site_id=c['site'].id,
            building_id=c['building'].id)))
        session.commit()
    c['auth']['scoped_accountant'] = {'Authorization': 'Bearer ' + mint_session_token(
        c['database'], accountant.id, c['settings'].auth_secret(), claims={'active_site_id': str(c['site'].id)})}

    def search(code, actor='accountant'):
        return c['client'].get('/api/v1/portal/finance/counter-lookup', params={'code': code}, headers=c['auth'][actor])

    code = c['unit'].unit_number
    assert search(code, 'resident').status_code == 403
    assert search(' ').status_code == 422
    assert expect(search(code[:-1]))['matches'] == []
    assert expect(search(other.account_number.lower(), 'scoped_accountant'))['matches'] == []
    matches = expect(search(code))['matches']
    assert {row['building_code'] for row in matches} == {c['building'].code, building.code}
    scoped = search(code, 'scoped_accountant')
    assert scoped.headers['cache-control'] == 'private, no-store'
    matches = expect(scoped)['matches']
    assert len(matches) == 1 and matches[0]['id'] == str(c['billing_account'].id)
    assert [period['id'] for period in matches[0]['periods']] == [str(c['period'].id)]


def test_counter_submit_and_tracking_through_invoice_download(controlled_case):
    c = controlled_case
    client, auth = c['client'], c['auth']
    unit = {'unit_id': str(c['unit'].id)}
    share = expect(client.post(f'{REGISTRATIONS}/owner/apartment-links', json=unit, headers=auth['resident']))
    location = expect(client.post(f'{REGISTRATIONS}/apartment-links/resolve', json={'code': share['code']}))
    candidate = {**applicant(c, '000000000011'), **location}
    with TestClient(client.app, client=('192.0.2.10', 50000)) as applicant_client:
        registration = expect(applicant_client.post(REGISTRATIONS, json=candidate), 201)
    confirmation = expect(client.post(f"{REGISTRATIONS}/owner/{registration['id']}/confirm", headers=auth['resident']))
    reviewed = expect(decide(c, {**registration, 'version': confirmation['version']}, identity_number=candidate['identity_number']))
    code = delivery(c, reviewed, channel='COUNTER', evidence_reference='SYN-RESIDENT-COUNTER')
    activated = expect(activate(client, reviewed, code['token']))
    login = expect(client.post('/api/v1/auth/login', json={'username': activated['username'], 'password': PASSWORD}))
    auth['payer'] = {'Authorization': 'Bearer ' + login['access_token']}

    def get(path, actor='payer', params=unit):
        return client.get('/api/v1/portal' + path, headers=auth[actor], params=params)

    grant_data = {'delegate_username': activated['username'], 'permissions': ['payment']}
    today = date.today()
    grant = dossier(c, 'DELEGATION', grant_data, start=str(today), end=str(today + timedelta(days=7)))
    assert get('/payable-invoices').status_code == 404
    assert action(c, f"/dossiers/{grant['id']}/actions", grant, 'APPROVE', 'resident').status_code == 403
    grant = approve_dossier(c, grant)
    permissions = expect(get('/profile'))['units'][0]['permissions']
    assert 'payment' in permissions and 'finance' not in permissions
    assert get('/invoices').status_code == 404
    assert get('/fee-sources').status_code == 404
    assert get('/payable-invoices', params={'unit_id': str(uuid4())}).status_code == 404

    invoice_id = issue(c, draft(c))['issued_invoice_ids'][0]
    with c['database'].get_session() as session:
        invoice = session.get(BillingInvoice, UUID(invoice_id))
        total, number = invoice.total_vnd, invoice.invoice_number
    payable = expect(get('/payable-invoices'))['items']
    assert len(payable) == 1 and payable[0]['id'] == invoice_id and payable[0]['outstanding_vnd'] == total
    assert set(payable[0]) == {'id', 'invoice_number', 'due_on', 'status', 'outstanding_vnd'}
    reminders = expect(get('/payment-reminders', params={}))
    assert reminders['items'] == [{'unit_id': unit['unit_id'], 'outstanding_vnd': total}]
    assert expect(get('/payment-reminders', 'resident', {})) == reminders
    assert get('/payment-reminders', 'accountant', {}).status_code == 404
    lookup = expect(get('/finance/counter-lookup', 'accountant', {'code': ' ' + number.lower() + ' '}))
    assert not lookup['receipt_match'] and len(lookup['matches']) == 1
    assert lookup['matches'][0]['invoice_id'] == invoice_id and lookup['matches'][0]['invoices'][0]['outstanding_vnd'] == total
    lookup_path = '/finance/records-lookup'
    assert get(lookup_path, 'resident', {'code': number}).status_code == 403
    assert get(lookup_path, 'accountant', {'code': '  '}).status_code == 422
    assert get(lookup_path, 'accountant', {'code': number, 'invoice_id': invoice_id}).status_code == 422
    assert expect(get(lookup_path, 'accountant', {'code': number[:-1]}))['invoices'] == []
    summary = get(lookup_path, 'accountant', {'code': ' ' + number.lower() + ' '})
    assert summary.headers['cache-control'] == 'private, no-store'
    match, = expect(summary)['invoices']
    assert (match['id'], match['unit_number'], match['building_code']) == (invoice_id, c['unit'].unit_number, c['building'].code)
    for lookup_code in (c['unit'].unit_number, c['billing_account'].account_number):
        assert invoice_id in {item['id'] for item in expect(get(lookup_path, 'accountant', {'code': lookup_code}))['invoices']}
    assert expect(get(lookup_path, 'accountant', {'invoice_id': invoice_id}))['invoices'] == [match]

    settings = c['settings']
    settings.vnpay_enabled = True
    settings.vnpay_tmn_code = 'SYNTHETC'
    settings.vnpay_hash_secret = SecretStr(secrets.token_urlsafe(32))
    settings.vnpay_tenant_id = c['tenant'].id
    settings.vnpay_service_account_id = c['maker'].id
    settings.vnpay_return_url = 'http://localhost/api/v1/portal/payments/vnpay/return'
    intent_body = {**unit, 'invoice_id': invoice_id}
    intent_key = uuid4().hex
    intent = expect(post(c, '/payment-intents', intent_body, 'payer', key=intent_key), 201)
    assert intent['amount_vnd'] == total and intent['payment_url'].startswith('https://')
    assert expect(post(c, '/payment-intents', intent_body, 'payer', key=intent_key), 201)['id'] == intent['id']
    assert post(c, '/payment-intents', intent_body, 'resident').status_code == 409
    assert expect(get('/payment-intents', 'resident'))['items'] == []
    assert [row['id'] for row in expect(get('/payment-intents'))['items']] == [intent['id']]
    intent_path = f"/payment-intents/{intent['id']}/query"
    assert action(c, intent_path, intent, 'QUERY', 'resident').status_code == 404

    received = payment(c, total, source='CASH')
    body = {
        'kind': 'ALLOCATE', 'period_id': str(c['period'].id), 'target_id': received['id'],
        'amount_vnd': total, 'reason': 'Synthetic confirmed receipt', 'evidence_reference': received['receipt_number'],
        'data': {'allocations': [{'invoice_id': invoice_id, 'amount_vnd': total}]},
    }
    preview = post(c, '/finance/commands/preview', body, 'accountant')
    assert preview.status_code == 200, preview.text
    command = {**body, 'expected_hash': preview.json()['calculation_hash'], 'submit_for_approval': True}
    key = uuid4().hex
    created = post(c, '/finance/commands', command, 'accountant', key=key)
    assert created.status_code == 201, created.text
    row = created.json()
    assert row['status'] == 'SUBMITTED'
    assert post(c, '/finance/commands', command, 'accountant', key=key).json()['id'] == row['id']
    assert post(c, '/finance/commands', command, 'accountant').json()['error']['code'] == 'ERR-ALLOCATION-IN-PROGRESS'
    route = '/api/v1/portal/finance/receipt-tracking'

    def track(code, actor='accountant'):
        return c['client'].get(route, params={'code': code}, headers=c['auth'][actor])

    tracking = track(received['receipt_number'].lower()).json()
    assert tracking['payments'][0]['proposal'] == {'id': row['id'], 'status': 'SUBMITTED'}
    assert tracking['invoices'][0]['outstanding_vnd'] == total
    assert tracking['invoices'][0]['download_available'] is False
    assert expect(get('/payment-reminders', params={})) == reminders
    receipt_lookup = expect(get('/finance/counter-lookup', 'accountant', {'code': received['receipt_number'].lower()}))
    assert receipt_lookup['receipt_match'] and receipt_lookup['payments'][0]['id'] == received['id']
    assert receipt_lookup['matches'][0]['pending_count'] == 1
    assert track(number, 'resident').status_code == 403
    assert track(number).json()['payments'][0]['id'] == received['id']
    assert action(c, f"/finance/commands/{row['id']}/actions", row, 'APPROVE', 'accountant').status_code == 403
    row = next_action(c, 'commands', row, 'APPROVE', 'checker')
    assert track(number).json()['payments'][0]['proposal']['status'] == 'APPROVED'
    next_action(c, 'commands', row, 'EXECUTE', data={'execution_reference': 'SYN-COUNTER-TRACKING'})
    result = track(number).json()
    assert result['payments'][0]['proposal']['status'] == 'EXECUTED'
    assert result['invoices'][0]['download_available'] is True
    assert result['invoices'][0]['outstanding_vnd'] == 0
    linked = expect(get(lookup_path, 'accountant', {'code': received['receipt_number'].lower()}))
    assert [item['id'] for item in linked['receipts']] == [received['id']]
    assert [(item['id'], item['outstanding_vnd']) for item in linked['invoices']] == [(invoice_id, 0)]
    account_invoices = {'billing_account_id': str(c['billing_account'].id), 'outstanding_only': True}
    filtered = expect(client.get('/api/v1/billing/invoices', params=account_invoices, headers=auth['accountant']))
    assert all(item['id'] != invoice_id for item in filtered['items'])
    assert expect(get('/payable-invoices'))['items'] == []
    assert expect(get('/payment-reminders', params={}))['items'] == []
    assert post(c, '/payment-intents', intent_body, 'payer', key=intent_key).status_code == 409
    download_path = f'/invoices/{invoice_id}/download'
    assert get(download_path).status_code == 404
    download = get(download_path, 'resident')
    assert download.status_code == 200 and download.content.startswith(b'PK')
    with ZipFile(BytesIO(download.content)) as document:
        invoice_text = ''.join(ElementTree.fromstring(document.read('word/document.xml')).itertext())
    assert number in invoice_text and c['unit'].unit_number in invoice_text
    assert f'Tiền đã thanh toán và phân bổ  {total:,} đồng'.replace(',', '.') in invoice_text

    with c['database'].get_session() as session:
        other_period = AccountingPeriod(tenant_id=c['tenant'].id, site_id=c['site'].id, building_id=c['building'].id,
            period_key='2026-10', period_start=date(2026, 10, 1), period_end=date(2026, 10, 31), status='OPEN')
        session.add(other_period)
        session.commit()
    next_month = {**c, 'period': other_period}
    other_invoice_id = UUID(issue(next_month, draft(next_month, rate=120))['issued_invoice_ids'][0])
    gateway_time = datetime.combine(c['period'].period_start, datetime.min.time(), tzinfo=vnpay.VN_TIMEZONE)
    callback = {'vnp_TmnCode': settings.vnpay_tmn_code, 'vnp_TxnRef': intent['reference'],
                'vnp_Amount': str(total * 100), 'vnp_ResponseCode': '00', 'vnp_TransactionStatus': '00',
                'vnp_TransactionNo': str(int(uuid4().hex[:12], 16)), 'vnp_PayDate': gateway_time.strftime('%Y%m%d%H%M%S')}
    callback['vnp_SecureHash'] = vnpay.sign(callback, settings.vnpay_hash_secret.get_secret_value())
    callback_path = '/api/v1/portal/payments/vnpay/ipn'
    assert expect(client.get(callback_path, params=callback))['RspCode'] == '00'
    assert expect(client.get(callback_path, params=callback))['RspCode'] == '02'
    with c['database'].get_session() as session:
        gateway_receipt = session.scalar(select(Payment).where(Payment.source_reference == 'VNPAY:' + callback['vnp_TransactionNo']))
        credit = session.scalar(select(OverpaymentCredit).where(OverpaymentCredit.payment_id == gateway_receipt.id))
        assert gateway_receipt.status == 'OVERPAID' and credit.remaining_vnd == total
        assert session.scalar(select(PaymentAllocation.id).where(PaymentAllocation.payment_id == gateway_receipt.id)) is None
        other_invoice = session.get(BillingInvoice, other_invoice_id)
        assert other_invoice.outstanding_vnd == other_invoice.total_vnd

    expect(action(c, f"/dossiers/{grant['id']}/actions", grant, 'REVOKE', 'checker'))
    assert get('/payable-invoices').status_code == 404
    assert get('/payment-intents').status_code == 404
    assert post(c, '/payment-intents', intent_body, 'payer', key=intent_key).status_code == 404


def test_allocation_reversal_preserves_original_and_ledger(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0]
    p=payment(c,5000)
    row=finance(c,'ALLOCATE',p['id'],data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':5000}]})
    execute(c,row)
    reversal=finance(c,'PAYMENT_REVERSE',p['id']);execute(c,reversal)
    with c['database'].get_session() as s:
        assert s.get(Payment,UUID(p['id'])).status=='REVERSED'
        invoice=s.get(BillingInvoice,UUID(invoice_id));assert invoice.outstanding_vnd==invoice.total_vnd
        assert len(s.scalars(select(PaymentAllocation).where(PaymentAllocation.payment_id==UUID(p['id']))).all())==1
        assert s.scalar(select(AllocationReversal.id).join(PaymentAllocation,PaymentAllocation.id==AllocationReversal.allocation_id).where(PaymentAllocation.payment_id==UUID(p['id'])))
        assert s.scalar(select(func.sum(ArLedgerEntry.debit_vnd-ArLedgerEntry.credit_vnd)).where(ArLedgerEntry.billing_account_id==c['billing_account'].id))==invoice.total_vnd
    p2=payment(c,5000)
    execute(c,finance(c,'ALLOCATE',p2['id'],data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':5000}]}))


def test_dispute_does_not_reduce_debt_and_reminder_policy(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0]
    body={'invoice_id':invoice_id,'kind':'DISPUTE','amount_vnd':1000,'reason':'Synthetic dispute'}
    r=post(c,'/finance/ar',body);assert r.status_code==201,r.text
    reminder={'invoice_id':invoice_id,'kind':'REMINDER','amount_vnd':5000,'reason':'Synthetic reminder','include_disputed':False}
    assert post(c,'/finance/ar',reminder,'accountant').status_code==409
    reminder['amount_vnd']=4000
    assert post(c,'/finance/ar',reminder,'accountant').status_code==201
    ar=c['client'].get('/api/v1/portal/finance/ar',params={'unit_id':str(c['unit'].id)},headers=c['auth']['resident']).json()
    assert ar['items'][0]['outstanding_vnd']==5000 and ar['items'][0]['disputed_vnd']==1000
    assert c['client'].get('/api/v1/portal/finance/commands',headers=c['auth']['resident']).status_code==403


def test_scoped_reopen_preserves_lock_and_reports_delta(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0]
    for status in ['CLOSING','CLOSED']:
        with c['database'].get_session() as s:p=s.get(__import__('app.models.billing',fromlist=['AccountingPeriod']).AccountingPeriod,c['period'].id)
        r=c['client'].post(f'/api/v1/billing/periods/{p.id}/transition',json={'status':status,'expected_version':p.version},headers=c['auth']['accountant']);assert r.status_code==200,r.text
    execute(c,finance(c,'PERIOD_LOCK',c['period'].id))
    assert post(c,'/finance/commands',{'kind':'CREDIT','period_id':str(c['period'].id),'target_id':invoice_id,'amount_vnd':100,'reason':'Synthetic','evidence_reference':'SYN'},'accountant').status_code==409
    grant=finance(c,'PERIOD_REOPEN',c['period'].id,data={'expires_at':(datetime.now(UTC)+timedelta(hours=1)).isoformat(),'allowed_kinds':['CREDIT'],'target_ids':[invoice_id]})
    execute(c,grant);execute(c,finance(c,'CREDIT',invoice_id,100))
    with c['database'].get_session() as s:
        assert s.get(__import__('app.models.billing',fromlist=['AccountingPeriod']).AccountingPeriod,c['period'].id).status=='LOCKED'
    delta=c['client'].get(f"/api/v1/portal/finance/periods/{c['period'].id}/delta",headers=c['auth']['accountant']).json()
    assert delta['items'][0]['delta_balance_vnd']==-100


def test_merge_keeps_original_ids_and_owner_access(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0]
    original_owner=c['owner'].id
    row=dossier(c,'PERSON_MERGE',{'source_person_id':str(original_owner),'target_person_id':str(c['payer'].id),'evidence_reference':'SYN-VERIFIED-DUPLICATE'},actor='accountant')
    assert action(c,f"/dossiers/{row['id']}/actions",row,'APPROVE','accountant').status_code==409
    approve_dossier(c,row)
    with c['database'].get_session() as s:
        assert s.get(Person,original_owner)
        assert s.scalar(select(UnitPersonRelationship.person_id).where(UnitPersonRelationship.unit_id==c['unit'].id))==original_owner
        assert s.get(BillingInvoice,UUID(invoice_id)).responsibility_snapshot['episodes'][0]['person_id']==str(original_owner)
    profile=c['client'].get('/api/v1/portal/profile',headers=c['auth']['resident'])
    assert profile.status_code==200,profile.text
    assert profile.json()['person']['id']==str(c['payer'].id)
    assert profile.json()['relationships'][0]['relationship_type']=='owner'
    assert post(c,'/dossiers',{'unit_id':str(c['unit'].id),'kind':'LEASE','title':'Synthetic after merge','valid_from':'2026-10-01','valid_to':'2027-01-01','data':{'target_person_id':str(original_owner),'contract_reference':'SYN-MERGED'}}).status_code==201


def test_handover_and_renovation_have_real_state_history(controlled_case):
    c=controlled_case
    bad=post(c,'/dossiers',{'unit_id':str(c['unit'].id),'person_id':str(c['owner'].id),'kind':'HANDOVER','title':'Synthetic handover','valid_from':'2026-09-01',
        'data':{'reference':'SYN-HO','checklist':['keys','meter'],'accepted_items':['keys'],'evidence_reference':'SYN-PROOF'}},'accountant')
    assert bad.status_code==422
    handover=dossier(c,'HANDOVER',{'reference':'SYN-HO','checklist':['keys'],'accepted_items':['keys'],'defects':[],'evidence_reference':'SYN-PROOF'},actor='accountant')
    approve_dossier(c,handover)
    row=dossier(c,'RENOVATION',{'description':'Synthetic works','contractor':'Synthetic company'},start='2026-10-01',end='2026-10-20')
    r=action(c,f"/dossiers/{row['id']}/deposit",row,'SET','accountant',{'required_vnd':0});assert r.status_code==200,r.text
    approved=approve_dossier(c,row)
    started=action(c,f"/dossiers/{row['id']}/actions",approved,'START','checker');assert started.status_code==200,started.text
    with c['database'].get_session() as s:
        from app.models.unit import Unit
        assert s.get(Unit,c['unit'].id).status=='UNDER_RENOVATION'
    finished=action(c,f"/dossiers/{row['id']}/actions",started.json(),'COMPLETE','checker');assert finished.status_code==200,finished.text
    with c['database'].get_session() as s:
        from app.models.unit import Unit
        assert s.get(Unit,c['unit'].id).status=='HANDED_OVER'
        assert s.scalar(select(PortalDossierEvent.id).where(PortalDossierEvent.dossier_id==UUID(row['id']),PortalDossierEvent.action=='START'))


def test_future_profile_worker_and_floor_unit_hierarchy(controlled_case,monkeypatch):
    c=controlled_case
    approve_dossier(c,dossier(c,'UNIT_PROFILE',{'area_m2':'75','evidence_reference':'SYN-AREA'},start='2026-10-10'))
    from app.models.unit import Unit
    with c['database'].get_session() as s:assert s.get(Unit,c['unit'].id).area_m2==50
    monkeypatch.setattr('app.services.property.business_date',lambda:date(2026,10,10))
    monkeypatch.setattr('app.services.portal_finance.business_date',lambda:date(2026,10,10))
    assert post(c,'/jobs/tick',{},'accountant').status_code==200
    with c['database'].get_session() as s:assert s.get(Unit,c['unit'].id).area_m2==75
    from test_steps4_5 import create, approve, record
    zone = create(c, '/property/nodes', {'kind': 'ZONE', 'code': 'SYN-ZONE', 'name': 'Synthetic zone', 'data': {}})
    approve(c, record(c, 'BUILDING_ZONE', {'zone_id': zone['id'], 'evidence_reference': 'SYN-ZONE-LINK'}))
    floor=post(c,'/property/nodes',{'kind':'FLOOR','code':'SYN-FLOOR','name':'Synthetic floor','building_id':str(c['building'].id),'parent_id':zone['id'],'data':{'floor_number':3}},'accountant')
    assert floor.status_code==200 or floor.status_code==201,floor.text
    new=post(c,'/property/units',{'floor_node_id':floor.json()['id'],'unit_number':'0301','area_m2':30},'accountant')
    assert new.status_code==201,new.text
    foreign=c['client'].get(f"/api/v1/portal/property/units/{new.json()['id']}/history",headers=c['auth']['resident']);assert foreign.status_code==404
    assert action(c,f"/property/nodes/{floor.json()['id']}/actions",floor.json(),'DEACTIVATE','accountant').status_code==409


def test_expired_approval_delegation_blocks_issue(controlled_case):
    c=controlled_case
    policy=post(c,'/finance/policies',{'code':'BILLING','purpose':'Synthetic director approval','approval_roles':['director'],'max_amount_vnd':10000},'accountant')
    assert policy.status_code==201,policy.text
    delegation=post(c,'/finance/delegations',{'delegate_account_id':str(c['checker'].id),'building_id':str(c['building'].id),'purpose':'BILLING',
        'valid_from':(datetime.now(UTC)-timedelta(hours=1)).isoformat(),'valid_to':(datetime.now(UTC)+timedelta(hours=1)).isoformat(),'reason':'Synthetic temporary approval'},'accountant')
    assert delegation.status_code==201,delegation.text
    row=next_action(c,'reviews',draft(c),'SUBMIT')
    row=next_action(c,'reviews',row,'APPROVE','checker')
    revoked=action(c,f"/finance/delegations/{delegation.json()['id']}/actions",delegation.json(),'REVOKE','accountant');assert revoked.status_code==200,revoked.text
    assert action(c,f"/finance/reviews/{row['id']}/actions",row,'ISSUE','accountant').status_code==403


def test_overpayment_credit_use_and_refund_reconciliation(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0]
    p=payment(c,7000)
    # Existing automatic allocation creates a traceable overpayment source.
    r=c['client'].post(f"/api/v1/billing/payments/{p['id']}/allocate",headers={**c['auth']['accountant'],'Idempotency-Key':uuid4().hex});assert r.status_code==200,r.text
    credit=r.json()['overpayment_credit'];assert credit['remaining_vnd']==2000
    refund=finance(c,'PAYMENT_REFUND',p['id'],1000)
    refund=next_action(c,'commands',refund,'SUBMIT');refund=next_action(c,'commands',refund,'APPROVE','checker')
    refund=next_action(c,'commands',refund,'MARK_UNCERTAIN')
    with c['database'].get_session() as s:assert s.get(OverpaymentCredit,UUID(credit['id'])).remaining_vnd==2000
    refund=next_action(c,'commands',refund,'CONFIRM_EXECUTION',data={'execution_reference':'SYN-REFUND'})
    with c['database'].get_session() as s:
        assert s.get(OverpaymentCredit,UUID(credit['id'])).remaining_vnd==1000
        assert s.get(BillingInvoice,UUID(invoice_id)).outstanding_vnd==0
    body={'kind':'PAYMENT_REVERSE','target_id':p['id'],'period_id':str(c['period'].id),'reason':'Synthetic reversal','evidence_reference':'SYN'}
    assert post(c,'/finance/commands',body,'accountant').status_code==409


def test_refund_from_receipt_tracks_approval_and_reconciliation(controlled_case):
    c = controlled_case
    client, auth = c['client'], c['auth']
    invoice_id = issue(c, draft(c))['issued_invoice_ids'][0]
    receipt = payment(c, 7000, source='CASH')
    execute(c, finance(c, 'ALLOCATE', receipt['id'], data={'allocations': [{'invoice_id': invoice_id, 'amount_vnd': 5000}]}))
    expect(post(c, '/finance/policies', {'code': 'PAYMENT_REFUND', 'purpose': 'Duyệt hoàn tiền đã đối soát',
        'approval_roles': ['admin'], 'max_amount_vnd': 10000}, 'checker'), 201)
    root = '/api/v1/portal/finance'
    source_path = f"{root}/receipt-refunds/source/{receipt['id']}"
    source = expect(client.get(source_path, headers=auth['accountant']))
    assert source['can_create'] and source['remaining_vnd'] == 2000 and source['unit_number'] == c['unit'].unit_number
    assert client.get(source_path, headers=auth['resident']).status_code == 403
    body = {'kind': 'PAYMENT_REFUND', 'target_id': receipt['id'], 'period_id': source['period_id'], 'amount_vnd': 1200,
            'reason': 'Ghi nhận yêu cầu hoàn phần thu thừa', 'evidence_reference': 'SYN-YEU-CAU', 'data': {'receipt_refund': True}}
    preview = expect(post(c, '/finance/commands/preview', body, 'accountant'))
    assert preview['snapshot']['credit_remaining_vnd'] == 2000
    submission = {**body, 'expected_hash': preview['calculation_hash'], 'submit_for_approval': True}
    stale = post(c, '/finance/commands', {**submission, 'amount_vnd': 1300}, 'accountant')
    assert stale.status_code == 409 and stale.json()['error']['code'] == 'ERR-FINANCE-SOURCE-STALE'
    row = expect(post(c, '/finance/commands', submission, 'accountant'), 201)
    identifier = row['id']
    assert row['status'] == 'SUBMITTED'
    duplicate = post(c, '/finance/commands', submission, 'accountant')
    assert duplicate.status_code == 409 and duplicate.json()['error']['code'] == 'ERR-REFUND-IN-PROGRESS'
    assert expect(client.get(source_path, headers=auth['accountant']))['active_id'] == identifier

    def detail(actor):
        return expect(client.get(f'{root}/receipt-refunds/{identifier}', headers=auth[actor]))

    def receipt_status():
        tracking = expect(client.get(f'{root}/counter-lookup', params={'code': receipt['receipt_number']}, headers=auth['accountant']))
        return tracking['payments'][0]['refund']

    def work_notices(actor):
        result = expect(client.get('/api/v1/notifications', params={'include_read': True}, headers=auth[actor]))
        return [notice['template_code'] for notice in result['items'] if notice['requires_work']
                and notice['template_snapshot'].get('receipt_refund_id') == identifier]

    assert work_notices('checker') == ['RECEIPT_REFUND_SUBMITTED']
    assert 'APPROVE' in detail('checker')['available_actions'] and 'APPROVE' not in detail('accountant')['available_actions']
    row = next_action(c, 'commands', row, 'REQUEST_INFO', 'checker')
    assert work_notices('accountant') == ['RECEIPT_REFUND_NEEDS_INFO']
    assert detail('accountant')['decision']['reason']
    changed = {**body, 'amount_vnd': 1100, 'evidence_reference': 'SYN-BO-SUNG'}
    amended = expect(post(c, f'/finance/receipt-refunds/{identifier}/preview', changed, 'accountant'))
    row = next_action(c, 'commands', row, 'SUPPLEMENT', data={
        'amount_vnd': 1100, 'evidence_reference': changed['evidence_reference'], 'expected_hash': amended['calculation_hash'],
    })
    row = next_action(c, 'commands', row, 'SUBMIT')
    row = next_action(c, 'commands', row, 'APPROVE', 'checker')
    assert work_notices('accountant') == ['RECEIPT_REFUND_APPROVED']
    assert receipt_status()['proposal']['status'] == 'APPROVED'
    assert receipt_status()['remaining_vnd'] == 2000
    assert action(c, f'/finance/commands/{identifier}/actions', row, 'EXECUTE', 'checker',
                  {'execution_reference': 'SYN-TRA-TIEN'}).status_code == 403
    row = next_action(c, 'commands', row, 'MARK_UNCERTAIN')
    assert receipt_status()['proposal']['status'] == 'RECONCILIATION' and receipt_status()['remaining_vnd'] == 2000
    assert action(c, f'/finance/commands/{identifier}/actions', row, 'CONFIRM_EXECUTION', 'accountant').status_code == 422
    ref = {'execution_reference': 'SYN-TRA-TIEN'}
    key = uuid4().hex
    posted = next_action(c, 'commands', row, 'CONFIRM_EXECUTION', data=ref, key=key)
    assert next_action(c, 'commands', row, 'CONFIRM_EXECUTION', data=ref, key=key) == posted
    assert receipt_status()['proposal']['status'] == 'EXECUTED' and receipt_status()['remaining_vnd'] == 900
    assert detail('accountant')['data']['execution_reference'] == ref['execution_reference']
    with c['database'].get_session() as session:
        assert session.get(BillingInvoice, UUID(invoice_id)).outstanding_vnd == 0


def test_partial_allocation_credit_use_same_invoice_and_reversal(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0]
    p=payment(c,7000)
    execute(c,finance(c,'ALLOCATE',p['id'],data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':3000}]}))
    with c['database'].get_session() as s:
        credit=s.scalar(select(OverpaymentCredit).where(OverpaymentCredit.payment_id==UUID(p['id'])))
        assert credit.remaining_vnd==4000
    execute(c,finance(c,'CREDIT_USE',credit.id,data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':2000}]}))
    with c['database'].get_session() as s:
        assert s.get(BillingInvoice,UUID(invoice_id)).outstanding_vnd==0
        assert s.scalar(select(func.sum(ArLedgerEntry.debit_vnd-ArLedgerEntry.credit_vnd)).where(ArLedgerEntry.billing_account_id==c['billing_account'].id))==0
    execute(c,finance(c,'PAYMENT_REVERSE',p['id']))
    with c['database'].get_session() as s:
        assert s.get(BillingInvoice,UUID(invoice_id)).outstanding_vnd==5000
        assert s.scalar(select(func.sum(ArLedgerEntry.debit_vnd-ArLedgerEntry.credit_vnd)).where(ArLedgerEntry.billing_account_id==c['billing_account'].id))==5000
    p2=payment(c,5000)
    execute(c,finance(c,'ALLOCATE',p2['id'],data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':5000}]}))


def test_refund_reservation_blocks_competing_use_and_allows_remaining_after_execution(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0];p=payment(c,7000)
    execute(c,finance(c,'ALLOCATE',p['id'],data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':3000}]}))
    with c['database'].get_session() as s:credit=s.scalar(select(OverpaymentCredit).where(OverpaymentCredit.payment_id==UUID(p['id'])))
    refund=finance(c,'PAYMENT_REFUND',p['id'],1000)
    refund=next_action(c,'commands',refund,'SUBMIT');refund=next_action(c,'commands',refund,'APPROVE','checker')
    use={'kind':'CREDIT_USE','target_id':str(credit.id),'period_id':str(c['period'].id),'reason':'Synthetic use',
        'evidence_reference':'SYN','data':{'allocations':[{'invoice_id':invoice_id,'amount_vnd':2000}]}}
    assert post(c,'/finance/commands',use,'accountant').status_code==409
    refund=next_action(c,'commands',refund,'MARK_UNCERTAIN')
    assert post(c,'/finance/commands',use,'accountant').status_code==409
    next_action(c,'commands',refund,'CONFIRM_EXECUTION',data={'execution_reference':'SYN-CASH-REFUND'})
    execute(c,finance(c,'CREDIT_USE',credit.id,data=use['data']))
    with c['database'].get_session() as s:assert s.get(OverpaymentCredit,credit.id).remaining_vnd==1000


def test_provider_refund_and_manual_commands_cannot_consume_same_source(controlled_case):
    from app.models.resident_portal import PortalFinancialAdjustment,PortalPaymentIntent
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0];p=payment(c,7000)
    execute(c,finance(c,'ALLOCATE',p['id'],data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':5000}]}))
    with c['database'].get_session() as s:
        scope={'tenant_id':c['tenant'].id,'site_id':c['site'].id,'building_id':c['building'].id,'unit_id':c['unit'].id,'account_id':c['maker'].id}
        intent=PortalPaymentIntent(**scope,invoice_id=UUID(invoice_id),reference='SYN-'+uuid4().hex,
            amount_vnd=7000,status='PAID',expires_at=datetime.now(UTC)+timedelta(hours=1),payment_id=UUID(p['id']),provider_amount_vnd=7000)
        s.add(intent);s.flush()
        prior=PortalFinancialAdjustment(**scope,kind='REFUND',invoice_id=UUID(invoice_id),payment_intent_id=intent.id,
            period_id=c['period'].id,amount_vnd=1000,reason='Synthetic reserved provider refund',status='RECONCILIATION',
            requested_by_id=c['maker'].id,approved_by_id=c['checker'].id)
        s.add(prior);s.commit()
    for kind,amount in [('PAYMENT_REFUND',1000),('PAYMENT_REVERSE',0)]:
        r=post(c,'/finance/commands',{'kind':kind,'target_id':p['id'],'period_id':str(c['period'].id),
            'amount_vnd':amount,'reason':'Synthetic competing command','evidence_reference':'SYN'},'accountant')
        assert r.status_code==409 and r.json()['error']['code']=='ERR-PAYMENT-RESERVED',r.text
    with c['database'].get_session() as s:
        prior=s.get(PortalFinancialAdjustment,prior.id);prior.status='REJECTED';prior.provider_status='09';s.commit()
    execute(c,finance(c,'PAYMENT_REFUND',p['id'],1000))
    r=post(c,'/adjustments',{'unit_id':str(c['unit'].id),'kind':'REFUND','invoice_id':invoice_id,
        'payment_intent_id':str(intent.id),'amount_vnd':1000,'reason':'Synthetic duplicate refund'},'accountant')
    assert r.status_code==409 and r.json()['error']['code']=='ERR-PAYMENT-RESERVED',r.text


def test_controlled_void_and_invalid_policy_supplement(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0]
    row=finance(c,'INVOICE_VOID',invoice_id)
    assert row['amount_vnd']==5000
    execute(c,row)
    with c['database'].get_session() as s:
        invoice=s.get(BillingInvoice,UUID(invoice_id))
        assert invoice.status=='VOID' and invoice.total_vnd==5000 and invoice.outstanding_vnd==0
        assert s.scalar(select(func.sum(ArLedgerEntry.debit_vnd-ArLedgerEntry.credit_vnd)).where(ArLedgerEntry.billing_account_id==c['billing_account'].id))==0
    policy=post(c,'/finance/policies',{'code':'CREDIT','purpose':'Synthetic approval','approval_roles':['admin'],'max_amount_vnd':10000},'accountant')
    assert policy.status_code==201,policy.text
    r=action(c,f"/finance/policies/{policy.json()['id']}/actions",policy.json(),'UPDATE','accountant',{'approval_roles':[]})
    assert r.status_code==422,r.text


def test_renovation_operation_restrictions_are_manager_decisions(controlled_case, monkeypatch):
    from datetime import timezone
    c=controlled_case
    today=datetime.now(timezone(timedelta(hours=7))).date()
    monkeypatch.setattr('app.services.portal_finance.business_date',lambda:today)
    monkeypatch.setattr('app.services.property.business_date',lambda:today)
    from test_portal_workflows import resource
    service=resource(c,'SERVICE')
    pending=post(c,'/enrollments',{'unit_id':str(c['unit'].id),'resource_id':service['id']},'resident')
    assert pending.status_code==201,pending.text
    row=dossier(c,'RENOVATION',{'description':'Synthetic works','contractor':'Synthetic company'},
                start=(today-timedelta(days=5)).isoformat(),end=(today+timedelta(days=15)).isoformat())
    r=action(c,f"/dossiers/{row['id']}/deposit",row,'SET','accountant',{'required_vnd':0});assert r.status_code==200,r.text
    row=approve_dossier(c,row)
    r=action(c,f"/dossiers/{row['id']}/actions",row,'START','checker',{'allowed_operations':['LEASE']});assert r.status_code==200,r.text
    blocked=action(c,f"/enrollments/{pending.json()['id']}/actions",pending.json(),'APPROVE','accountant',{'effective_on':today.isoformat()})
    assert blocked.status_code==409 and blocked.json()['error']['code']=='ERR-RENOVATION-RESTRICTED',blocked.text
    assert post(c,'/dossiers',{'unit_id':str(c['unit'].id),'kind':'MOVE_IN','title':'Synthetic blocked move',
        'valid_from':today.isoformat(),'data':{'target_person_id':str(c['payer'].id)}},'resident').status_code==409
    allowed=dossier(c,'LEASE',{'target_person_id':str(c['payer'].id),'contract_reference':'SYN-ALLOWED'},
                    start=today.isoformat(),end=(today+timedelta(days=20)).isoformat())
    approve_dossier(c,allowed)


def test_allocation_approval_limit_uses_derived_amount_and_rejects_boolean_money(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0];p=payment(c,5000)
    policy=post(c,'/finance/policies',{'code':'ALLOCATE','purpose':'Synthetic threshold','approval_roles':['admin'],'max_amount_vnd':4999},'accountant')
    assert policy.status_code==201,policy.text
    row=finance(c,'ALLOCATE',p['id'],data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':5000}]})
    assert row['amount_vnd']==5000
    row=next_action(c,'commands',row,'SUBMIT')
    denied=action(c,f"/finance/commands/{row['id']}/actions",row,'APPROVE','checker')
    assert denied.status_code==409 and denied.json()['error']['code']=='ERR-APPROVAL-LIMIT',denied.text
    invalid=post(c,'/finance/commands',{'kind':'CREDIT','target_id':invoice_id,'period_id':str(c['period'].id),
        'amount_vnd':True,'reason':'Synthetic bad money','evidence_reference':'SYN'},'accountant')
    assert invalid.status_code==422,invalid.text


def test_account_suspend_resume_and_close_require_settled_balance(controlled_case):
    c=controlled_case;invoice_id=issue(c,draft(c))['issued_invoice_ids'][0]
    from app.services.portal_finance import business_date
    data={'effective_on':str(business_date())}
    body={'kind':'ACCOUNT_CLOSE','target_id':str(c['billing_account'].id),'period_id':str(c['period'].id),
        'reason':'Synthetic close','evidence_reference':'SYN','data':data}
    assert post(c,'/finance/commands',body,'accountant').json()['error']['code']=='ERR-ACCOUNT-BALANCE'
    execute(c,finance(c,'ACCOUNT_SUSPEND',c['billing_account'].id,data=data))
    with c['database'].get_session() as s:
        from app.models.billing import BillingAccount
        assert s.get(BillingAccount,c['billing_account'].id).status=='SUSPENDED'
    execute(c,finance(c,'ACCOUNT_RESUME',c['billing_account'].id,data=data))
    p=payment(c,5000);execute(c,finance(c,'ALLOCATE',p['id'],data={'allocations':[{'invoice_id':invoice_id,'amount_vnd':5000}]}))
    execute(c,finance(c,'ACCOUNT_CLOSE',c['billing_account'].id,data=data))
    with c['database'].get_session() as s:assert s.get(BillingAccount,c['billing_account'].id).status=='CLOSED'


def test_delegation_context_filters_grantors_and_preserves_merged_ownership(controlled_case, monkeypatch):
    from app.core.policy import context_for_account
    from app.services.property import person_family

    c = controlled_case
    today = date.today()
    scope = dict(tenant_id=c['tenant'].id, site_id=c['site'].id,
                 building_id=c['building'].id, unit_id=c['unit'].id)
    with c['database'].get_session() as session:
        owner_account = session.scalar(select(Account).where(Account.person_id == c['owner'].id))
        people = [Person(tenant_id=c['tenant'].id, full_name='Synthetic identity ' + str(i),
                         phone_masked='***', email_masked='***') for i in range(9)]
        session.add_all(people); session.flush()
        delegate = Account(tenant_id=c['tenant'].id, person_id=people[0].id,
                           username='delegate_' + uuid4().hex, full_name='Synthetic delegate',
                           hashed_password='token-only-test-account')
        others = [Account(tenant_id=c['tenant'].id, person_id=person.id,
                          username='grantor_' + uuid4().hex, full_name='Synthetic grantor',
                          hashed_password='token-only-test-account') for person in people[3:]]
        session.add_all([delegate, *others]); session.flush()
        session.add(AccountRole(account_id=delegate.id, role='resident', site_id=c['site'].id,
                                building_id=c['building'].id))

        def record(grantor, recipient, permissions, **changes):
            dossier = PortalDossier(**scope, account_id=grantor.id, person_id=grantor.person_id,
                                    kind='DELEGATION', title='Synthetic authority', data={},
                                    valid_from=today - timedelta(days=10), status='APPROVED')
            session.add(dossier); session.flush()
            values = dict(delegate_person_id=recipient.id, permissions=permissions,
                          valid_from=today - timedelta(days=5), valid_to=today + timedelta(days=5))
            values.update(changes)
            delegation = ResidentDelegation(**scope, account_id=grantor.id,
                                           dossier_id=dossier.id, **values)
            session.add(delegation)
            return dossier

        proof = record(owner_account, people[1], ['requests'])
        session.add_all([
            PersonMerge(**scope, account_id=owner_account.id, dossier_id=proof.id,
                        source_person_id=people[1].id, target_person_id=people[0].id,
                        evidence_reference='SYN-DELEGATE-MERGE'),
            PersonMerge(**scope, account_id=owner_account.id, dossier_id=proof.id,
                        source_person_id=c['owner'].id, target_person_id=people[2].id,
                        evidence_reference='SYN-OWNER-MERGE'),
        ])
        owner_account.person_id = people[2].id
        record(others[0], people[1], ['finance'])  # Not an owner: cannot borrow the real owner's identity.
        record(others[1], people[1], ['finance'], valid_to=today)
        record(others[2], people[1], ['finance'], revoked_at=datetime.now(UTC))
        record(others[3], people[8], ['finance'])  # Recipient is another resident.
        record(others[4], people[1], ['finance']); others[4].is_active = False
        record(others[5], people[1], ['finance'], valid_from=today + timedelta(days=1))
        session.commit()
        consulted = []

        def tracked_family(db_session, tenant_id, person_id):
            consulted.append(person_id)
            return person_family(db_session, tenant_id, person_id)

        monkeypatch.setattr('app.services.property.person_family', tracked_family)
        context = context_for_account(session, delegate, c['site'].id)
        assert set(context.resident_delegations) == {(c['unit'].id, ('requests',))}
        assert set(consulted) == {delegate.person_id, owner_account.person_id, others[0].person_id}
        assert set(context.resident_delegation_grantors) == {(c['unit'].id, owner_account.id, ('requests',))}

        ownership = session.scalar(select(UnitPersonRelationship).where(
            UnitPersonRelationship.unit_id == c['unit'].id,
            UnitPersonRelationship.person_id == c['owner'].id))
        ownership.valid_to = today; session.flush()
        assert context_for_account(session, delegate, c['site'].id).resident_delegations == ()
        ownership.valid_to = None; owner_account.is_active = False; session.flush()
        consulted.clear()
        assert context_for_account(session, delegate, c['site'].id).resident_delegations == ()
        assert owner_account.person_id not in consulted


def test_credit_exceeding_outstanding_creates_overpayment_and_allows_account_close(controlled_case, monkeypatch):
    from app.models.billing import AccountingPeriod, OverpaymentCredit
    c = controlled_case
    invoice_id = issue(c, draft(c))['issued_invoice_ids'][0]
    with c['database'].get_session() as s:
        issued_invoice = s.get(BillingInvoice, UUID(invoice_id))
        assert issued_invoice.due_on == issued_invoice.issued_on + timedelta(days=15)
    p1 = payment(c, 2000)
    p2 = payment(c, 3000)
    execute(c, finance(c, 'ALLOCATE', p1['id'], data={'allocations': [{'invoice_id': invoice_id, 'amount_vnd': 2000}]}))
    execute(c, finance(c, 'ALLOCATE', p2['id'], data={'allocations': [{'invoice_id': invoice_id, 'amount_vnd': 3000}]}))
    # Credit 3500 > 0 outstanding splits across p2 (3000) and p1 (500) so neither exceeds its paid amount.
    execute(c, finance(c, 'CREDIT', invoice_id, 3500))
    with c['database'].get_session() as s:
        inv = s.get(BillingInvoice, UUID(invoice_id))
        pay1 = s.get(Payment, UUID(p1['id']))
        pay2 = s.get(Payment, UUID(p2['id']))
        cr1 = s.scalar(select(OverpaymentCredit).where(OverpaymentCredit.payment_id == pay1.id))
        cr2 = s.scalar(select(OverpaymentCredit).where(OverpaymentCredit.payment_id == pay2.id))
        ledger_net = s.scalar(select(func.coalesce(func.sum(ArLedgerEntry.debit_vnd - ArLedgerEntry.credit_vnd), 0)).where(
            ArLedgerEntry.billing_account_id == c['billing_account'].id))
        assert inv.outstanding_vnd == 0 and inv.status == 'PAID'
        assert pay1.status == 'OVERPAID' and pay2.status == 'OVERPAID'
        assert cr2 is not None and cr2.remaining_vnd == 3000 and cr2.original_vnd <= pay2.amount_vnd
        assert cr1 is not None and cr1.remaining_vnd == 500 and cr1.original_vnd <= pay1.amount_vnd
        assert ledger_net == 0
    for pid in (p1['id'], p2['id']):
        rev = post(c, '/finance/commands', {'kind': 'PAYMENT_REVERSE', 'period_id': str(c['period'].id), 'target_id': pid,
            'amount_vnd': 0, 'reason': 'Synthetic reverse blocked', 'evidence_reference': 'SYN-REV'}, 'accountant')
        assert rev.status_code == 409
    next_period = c['client'].post('/api/v1/billing/periods', headers={**c['auth']['accountant'], 'Idempotency-Key': uuid4().hex}, json={
        'building_id': str(c['building'].id), 'period_key': '2026-10',
        'period_start': '2026-10-01', 'period_end': '2026-10-31', 'cutoff_at': '2026-10-20T00:00:00Z',
    })
    assert next_period.status_code == 201, next_period.text
    oct_period_id = next_period.json()['id']
    # Refund in October against September receipts; verify cross-period FINANCIAL report captures both refunds!
    monkeypatch.setattr('app.services.financial_control.utc_now', lambda: datetime(2026, 10, 15, 8, 0, tzinfo=UTC))
    monkeypatch.setattr('app.api.operational_reports.utc_now', lambda: datetime(2026, 10, 15, 8, 0, tzinfo=UTC))
    for pid, amt in ((p2['id'], 3000), (p1['id'], 500)):
        ref_cmd = post(c, '/finance/commands', {
            'kind': 'PAYMENT_REFUND', 'period_id': oct_period_id, 'target_id': pid,
            'amount_vnd': amt, 'reason': 'Hoàn tiền thừa kỳ sau', 'evidence_reference': 'SYN-REF-' + pid[:6],
        }, 'accountant')
        assert ref_cmd.status_code == 201, ref_cmd.text
        execute(c, ref_cmd.json())
    rep = post(c, '/control/reports', {'building_id': str(c['building'].id), 'kind': 'FINANCIAL', 'period_id': oct_period_id}, 'accountant')
    assert rep.status_code == 201, rep.text
    assert rep.json()['metrics']['cash_refunded_vnd']['value'] == 3500
    monkeypatch.setattr('app.services.portal_finance.business_date', lambda: date(2026, 10, 15))
    close_cmd = post(c, '/finance/commands', {
        'kind': 'ACCOUNT_CLOSE', 'period_id': oct_period_id, 'target_id': str(c['billing_account'].id),
        'amount_vnd': 0, 'reason': 'Chốt sổ đóng tài khoản', 'evidence_reference': 'SYN-CLOSE',
        'data': {'effective_on': '2026-10-10'},
    }, 'accountant')
    assert close_cmd.status_code == 201, close_cmd.text
    execute(c, close_cmd.json())
    with c['database'].get_session() as s:
        assert s.get(BillingAccount, c['billing_account'].id).status == 'CLOSED'
