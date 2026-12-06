"""Real SDK/HTTP localhost checks: trickling bytes must not reset the total budget."""
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from itlr.chatbot import llm_client as lc


@pytest.fixture(params=['openai', 'ollama'])
def trickling_provider(monkeypatch, request):
    import openai  # noqa: F401 - load the SDK before timing transport; imports are a separate cost.

    closed = threading.Event()
    stop = threading.Event()
    state = {'first_delta': False}
    provider = request.param

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            streaming = payload.get('stream')
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream' if streaming else 'application/json')
            self.end_headers()
            try:
                if streaming and state['first_delta']:
                    if provider == 'openai':
                        event = {'choices': [{'index': 0, 'delta': {'content': 'draft'},
                                               'finish_reason': None}]}
                        delta = ('data: ' + json.dumps(event) + '\n\n').encode()
                    else:
                        delta = b'{"message":{"content":"draft"},"done":false}\n'
                    self.wfile.write(delta)
                    self.wfile.flush()
                # Neither SSE comments nor unfinished JSON yield a completion to the SDK.
                for _ in range(80):
                    if stop.is_set():
                        break
                    heartbeat = b': heartbeat\n\n' if provider == 'openai' else b' '
                    self.wfile.write(heartbeat if streaming else b' ')
                    self.wfile.flush()
                    stop.wait(.02)
            except (BrokenPipeError, ConnectionResetError):
                closed.set()

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv('OPENAI_API_KEY', 'fixture-only')
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    monkeypatch.setenv('ITLR_LLM_LOCAL_ONLY', '0')
    monkeypatch.setenv('USE_OLLAMA', '0')
    monkeypatch.setenv('OPENAI_BASE_URL', f'http://127.0.0.1:{server.server_port}/v1')
    monkeypatch.setenv('DEEPSEEK_TIMEOUT_S', '.15')
    monkeypatch.setenv('DEEPSEEK_STREAM_TIMEOUT_S', '.15')
    monkeypatch.setenv('DEEPSEEK_RETRIES', '1')
    if provider == 'ollama':
        monkeypatch.setenv('ITLR_LLM_LOCAL_ONLY', '1')
        monkeypatch.setenv('USE_OLLAMA', '1')
        monkeypatch.setenv('OLLAMA_BASE_URL', f'http://127.0.0.1:{server.server_port}')
        monkeypatch.setenv('OLLAMA_MODEL', 'fixture-only')
        monkeypatch.setenv('OLLAMA_TIMEOUT', '.15')
        monkeypatch.setattr(lc, 'ollama_reachable', lambda: True)
    try:
        yield provider, state, closed
    finally:
        stop.set()
        server.shutdown()
        server.server_close()
        thread.join(2)


@pytest.mark.parametrize('mode', ['chat', 'stream', 'astream'])
def test_total_deadline_closes_trickling_connection(trickling_provider, mode):
    provider, _state, closed = trickling_provider
    start = time.monotonic()
    with pytest.raises(lc.LLMError):
        if mode == 'chat':
            lc.chat([])
        elif mode == 'stream':
            list(lc.stream([]))
        else:
            async def run():
                return [piece async for piece in lc.astream([])]
            asyncio.run(run())
    elapsed = time.monotonic() - start
    assert elapsed < .7
    assert closed.wait(.5), 'Provider socket was not closed at the deadline'
    print(f'{provider} {mode}: deadline=.15s elapsed={elapsed:.3f}s socket_closed=True')


@pytest.mark.parametrize('mode', ['stream', 'astream'])
def test_deadline_remains_active_after_first_delta(trickling_provider, mode):
    provider, state, closed = trickling_provider
    state['first_delta'] = True
    pieces = []
    start = time.monotonic()
    with pytest.raises(lc.LLMError):
        if mode == 'stream':
            for piece in lc.stream([]):
                pieces.append(piece)
        else:
            async def run():
                async for piece in lc.astream([]):
                    pieces.append(piece)
            asyncio.run(run())
    elapsed = time.monotonic() - start
    assert pieces == ['draft']
    assert elapsed < .7
    assert closed.wait(.5)
    print(f'{provider} {mode} after_delta: deadline=.15s elapsed={elapsed:.3f}s socket_closed=True')


def test_sync_api_inside_running_loop_fails_explicitly_without_coroutine_leak():
    async def run():
        with pytest.raises(lc.LLMError, match='achat/astream'):
            lc.chat([])
        with pytest.raises(lc.LLMError, match='achat/astream'):
            next(lc.stream([]))
    asyncio.run(run())
