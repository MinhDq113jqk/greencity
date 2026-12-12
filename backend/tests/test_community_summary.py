"""Exercise survey participation and scoped aggregation with synthetic records."""

from datetime import UTC, datetime, timedelta
import json
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.models.account import Account, AccountRole
from app.models.building import Building
from app.models.operational_control import CommunityResponse
from app.models.unit import Unit
from app.services.community_summary import comment_signals
from app.services.local_assistant_client import LocalAssistantError
from auth_test_support import mint_session_token
from test_step1_fee_proration import concurrent_case
from test_steps2_3 import controlled_case
from test_steps4_5 import act, create, post


@pytest.mark.skipif(os.getenv('GREENCITY_ISOLATED_SECURITY_TESTS') != '1', reason='Disposable PostgreSQL required')
def test_survey_comments_and_totals_stay_within_the_selected_building(controlled_case, monkeypatch):
    case = controlled_case
    client = case['client']
    row = create(case, '/content', {'building_id': str(case['building'].id), 'kind': 'SURVEY', 'title': 'Synthetic survey',
        'body': 'Synthetic body', 'publish_at': (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        'policy': {'options': ['YES', 'NO']}})
    actions = f"/content/{row['id']}/actions"
    row = act(case, actions, row, 'SUBMIT')
    row = act(case, actions, row, 'APPROVE', 'content_director')
    row = act(case, actions, row, 'PUBLISH')
    path = f"/control/content/{row['id']}/responses"
    query = f"/api/v1/ai/community/{row['id']}/summarize-responses"
    vote = {'unit_id': str(case['unit'].id), 'answer': 'YES', 'survey_comment': '  Vệ sinh rất tốt PRIVATE 0123456789  '}
    submitted = post(case, path, vote, key='survey-comment-001')
    assert submitted.status_code == 201, submitted.text
    assert 'survey_comment' not in submitted.json()
    assert post(case, path, vote, key='survey-comment-001').json()['id'] == submitted.json()['id']
    assert post(case, path, vote).status_code == 409
    with case['database'].get_session() as session:
        response = session.get(CommunityResponse, UUID(submitted.json()['id']))
        assert response.survey_comment == vote['survey_comment'].strip()
        local_building = response.building_id
        outside = Building(site_id=case['site'].id, code='OUTSIDE', name='Synthetic outside')
        outsider = Account(tenant_id=case['tenant'].id, username='outside_' + uuid4().hex,
                           full_name='Synthetic worker', hashed_password='token-only-test-account')
        session.add_all([outside, outsider]); session.flush()
        session.add(AccountRole(account_id=outsider.id, site_id=case['site'].id, building_id=outside.id, role='cskh'))
        for index, comment in enumerate(('Vệ sinh rất tốt', 'Bãi xe quá chậm', 'Bãi xe quá chậm', 'Thang máy rất tốt', None)):
            unit = Unit(building_id=local_building, unit_number='SURVEY-' + str(index), floor=1, area_m2=50, status='occupied')
            session.add(unit); session.flush()
            session.add(CommunityResponse(tenant_id=response.tenant_id, site_id=response.site_id, building_id=local_building,
                unit_id=unit.id, account_id=response.account_id, content_id=response.content_id,
                answer='NO', survey_comment=comment, quantity=1))
        session.commit()
    outsider_auth = {'Authorization': 'Bearer ' + mint_session_token(case['database'], outsider.id, case['settings'].auth_secret(),
        claims={'active_site_id': str(case['site'].id)})}
    assert client.post(query, headers=case['auth']['cskh']).status_code == 503
    monkeypatch.setattr(case['settings'], 'ai_community_summary_enabled', True)
    assert client.post(query, headers=outsider_auth).status_code == 404
    assert client.post(query, headers=case['auth']['resident']).status_code == 403
    assert client.post(query, headers=case['auth']['cskh'], params={'building_id': str(outside.id)}).status_code == 404
    previous = client.get('/api/v1/portal' + path, headers=case['auth']['cskh']).json()
    assert previous['can_summarize'] and 'PRIVATE' not in json.dumps(previous)

    class Ranker:
        offline = False

        async def generate_content(self, prompt, **kwargs):
            assert 'PRIVATE' not in prompt and '0123456789' not in prompt
            signals = json.loads(prompt)
            assert all(set(row) == {'index', 'topics', 'tones'} for row in signals)
            if self.offline:
                raise LocalAssistantError('Offline test')
            return json.dumps({'items': [{'index': item['index'], 'topic': item['topics'][0], 'tone': item['tones'][0]}
                                        for item in signals]})

    ranker = Ranker()
    monkeypatch.setattr(client.app.state, 'local_assistant_client', ranker, raising=False)
    report = client.post(query, headers=case['auth']['cskh'], params={'building_id': str(local_building)})
    assert report.status_code == 200, report.text
    summary = report.json()
    assert report.headers['cache-control'] == 'private, no-store'
    assert summary['mode'] == 'MODEL' and summary['comments'] == 5 and summary['responses'] == 6
    assert summary['options'] == [{'label': 'YES', 'count': 1}, {'label': 'NO', 'count': 5}]
    assert sum(group['count'] for group in summary['topics']) == 5
    assert summary['tones'] == {'POSITIVE': 3, 'NEGATIVE': 2, 'NEUTRAL': 0}
    assert len(summary['representatives']) == 2 and 'PRIVATE' not in report.text
    ranker.offline = True
    fallback = client.post(query, headers=case['auth']['cskh']).json()
    assert fallback == summary | {'mode': 'RULES'}


@pytest.mark.parametrize(("comment", "tones"), [
    ("Hành lang không sạch sẽ.", ["NEGATIVE"]),
    ("Chăm sóc khách hàng chưa nhanh chóng.", ["NEGATIVE"]),
    ("Nhân viên không hề nhiệt tình.", ["NEGATIVE"]),
    ("Nhà xe không sạch sẽ, nhân viên rất tốt.", ["POSITIVE", "NEGATIVE"]),
    ("Hành lang sạch sẽ, nhân viên nhiệt tình.", ["POSITIVE"]),
])
def test_negated_positive_survey_phrase_is_not_counted_as_positive(comment, tones):
    assert comment_signals(comment)[1] == tones


@pytest.mark.parametrize('comments', [[], ['Vệ sinh rất tốt', 'Mong có thêm thang máy']])
def test_too_few_survey_comments_do_not_call_a_model(comments):
    from asyncio import run
    from app.services.community_summary import summarize_comments

    async def fail(*args, **kwargs):
        pytest.fail('Model was called with too few survey comments')

    model = type('Model', (), {'generate_content': fail})()
    assert run(summarize_comments(model, comments, None)) == {
        'mode': 'INSUFFICIENT', 'topics': [], 'tones': {}, 'representatives': [],
    }
