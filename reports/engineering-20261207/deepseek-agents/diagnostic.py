import asyncio, getpass, json, os, time
from pathlib import Path
import httpx
os.environ['DEEPSEEK_API_KEY'] = getpass.getpass('DeepSeek key (hidden): ')
os.environ.update(ITLR_LLM_LOCAL_ONLY='0', USE_OLLAMA='0', DEEPSEEK_BASE_URL='https://api.deepseek.com', DEEPSEEK_TIMEOUT_S='40', DEEPSEEK_MAX_RETRIES='1', ITLR_AGENT_LLM='1')
os.environ.pop('OPENAI_API_KEY', None)
async def main():
    report = {'provider': 'deepseek', 'endpoint': 'https://api.deepseek.com', 'results': []}
    async with httpx.AsyncClient(timeout=25, trust_env=False, follow_redirects=False) as client:
        response = await client.get('https://api.deepseek.com/models', headers={'Authorization': 'Bearer ' + os.environ['DEEPSEEK_API_KEY']})
        report['models_http_status'] = response.status_code
        if response.status_code != 200:
            print(json.dumps(report)); return
        models = [v['id'] for v in response.json().get('data', [])]
        print(json.dumps({'available_models': models}))
        selected = next((m for m in ('deepseek-chat','deepseek-flash','deepseek-v4-flash') if m in models), None)
        if selected is None:
            print('No verified chat model available'); return
        os.environ['DEEPSEEK_MODEL'] = selected
        report['model'] = selected
    from openai import AsyncOpenAI
    from itlr.agent.plan import build_plan
    from itlr.agent.contracts import PlanRequest, CoachRequest
    from itlr.agent.coach import _prompt
    plan = build_plan(PlanRequest(goal='Xây API quản lý chi tiêu',level='beginner',quiz_score=1,self_rating=1,weekly_minutes=300))
    req = CoachRequest(goal='Xây API quản lý chi tiêu', level='beginner',task=plan.milestones[0].tasks[0],message='Giải thích nhiệm vụ này và gợi ý bước đầu tiên, tối đa 120 từ.')
    async with AsyncOpenAI(api_key=os.environ['DEEPSEEK_API_KEY'],base_url='https://api.deepseek.com',max_retries=0,timeout=40) as client:
        for mode in ('default','disabled'):
            kw = {} if mode == 'default' else {'extra_body':{'thinking':{'type':'disabled'}}}
            t=time.monotonic()
            r=await client.chat.completions.create(model=selected,messages=_prompt(req,[],[]),max_tokens=500,temperature=.3,**kw)
            c=r.choices[0]
            report['results'].append({'mode':mode,'finish_reason':c.finish_reason,'answer_chars':len(c.message.content or ''),'reasoning_chars':len(getattr(c.message,'reasoning_content','') or ''),'latency_s':round(time.monotonic()-t,3),'usage':r.usage.model_dump()})
    Path('reports/engineering-20261207/deepseek-agents/diagnostic.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
asyncio.run(main())
