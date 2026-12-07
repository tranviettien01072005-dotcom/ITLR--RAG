"""Deployment intent must produce deployment practice, not an API tutorial."""
import pytest
from itlr.agent.contracts import PlanRequest
from itlr.agent.plan import build_plan


def request(goal='Tôi muốn thực hành deploy ứng dụng', **overrides):
    return PlanRequest(goal=goal, level='beginner', quiz_score=1, self_rating=1,
                       weekly_minutes=300, **overrides)


def test_deployment_goal_builds_framework_neutral_practical_plan():
    plan = build_plan(request())
    assert plan.project_slug == 'deploy-app'
    text = plan.model_dump_json().lower()
    assert 'fastapi' not in text and '/expenses' not in text
    assert 'dockerfile' in text and 'rollback' in text and 'localhost' in text
    assert 'không chạy' in text
    tasks = [t for m in plan.milestones for t in m.tasks]
    assert {c.target for t in tasks for c in t.criteria} >= {
        'app_contract', 'dockerfile', 'runtime_config', 'compose', 'healthcheck', 'rollback'}
    assert all(t.deliverable and t.hint_ladder and t.evidence_requirements for t in tasks)


@pytest.mark.parametrize('goal', ['Học deployment', 'Thực hành triển khai ứng dụng', 'Hoc trien khai Docker', 'Tôi muốn học DevOps'])
def test_deployment_intents_select_deployment(goal):
    assert build_plan(request(goal)).project_slug == 'deploy-app'


def test_deployment_pace_changes_without_lowering_acceptance():
    slow = request().model_copy(update={'weekly_minutes':60})
    fast = request().model_copy(update={'weekly_minutes':600})
    a,b = build_plan(slow),build_plan(fast)
    assert a.estimated_weeks > b.estimated_weeks
    assert [t.criteria for m in a.milestones for t in m.tasks] == [t.criteria for m in b.milestones for t in m.tasks]


def test_explicit_project_overrides_goal_inference():
    assert build_plan(request('Học deploy', project_slug='expense-api')).project_slug == 'expense-api'
    assert build_plan(request('Ứng dụng Node.js', project_slug='deploy-app')).project_slug == 'deploy-app'


def test_deployment_retrieval_uses_project_specific_queries(monkeypatch):
    import asyncio
    from itlr.agent import orchestrator
    captured = []
    def search(engine, queries, limit):
        captured.extend(queries.values())
        return {}, 'unavailable'
    monkeypatch.setattr(orchestrator, 'search_resources', search)
    result = asyncio.run(orchestrator.run_plan(request(), object()))
    assert result['result']['project_slug'] == 'deploy-app'
    assert any('Docker' in query for query in captured)
    assert all('FastAPI' not in query for query in captured)
