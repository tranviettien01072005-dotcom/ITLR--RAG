"""LLM client dùng chung — DeepSeek (OpenAI-compatible) là LLM CHÍNH của hệ thống.

Trách nhiệm:
  - Thứ tự ưu tiên provider: DeepSeek → OpenAI → Ollama.
  - Retry với exponential backoff, timeout; lỗi được BÁO RÕ (LLMError) thay vì nuốt âm thầm.
  - Tracking token usage + chi phí ước lượng (theo bảng giá); KHÔNG log API key (luôn mask).
  - Trim messages theo ngân sách context (giữ system, ưu tiên lượt MỚI NHẤT).

DeepSeek CHỈ đảm nhiệm phần SINH CÂU TRẢ LỜI (generation). Retrieval (E5/BGE + BM25/
TF-IDF + RRF + Qdrant + Cross-Encoder + MMR) giữ nguyên như cũ.
"""

from __future__ import annotations

import asyncio
import codecs
import json
import logging
import math
import os
import time
import urllib.parse
import urllib.request
from contextlib import aclosing
from dataclasses import dataclass
from threading import Lock
from typing import AsyncIterator, Iterator, Optional

logger = logging.getLogger("itlr.llm")

DEFAULT_BASE_URLS = {
    "deepseek": "https://api.deepseek.com",
    "openai": "https://api.openai.com/v1",
}

DEFAULT_MODELS = {
    "deepseek": "deepseek-flash",   # tên model yêu cầu; override qua DEEPSEEK_MODEL
    "openai": "gpt-4o-mini",
    "ollama": "qwen2.5:3b",
}

# Bảng giá USD / 1M tokens (ước tính dùng để báo cáo chi phí; có thể cập nhật khi cần).
PRICE_PER_1M = {
    "deepseek": {"input": 0.27, "output": 1.10},
    "openai": {"input": 0.15, "output": 0.60},
    "ollama": {"input": 0.0, "output": 0.0},
}

DEFAULT_RETRIES = 3          # tổng số lần thử (1 lần + 2 retry)
DEFAULT_BACKOFF_S = 0.8      # giây, nhân đôi mỗi lần retry
STREAM_RETRY_MAX_BACKOFF = 6.4

DEFAULT_TEMPERATURE = 0.3    # thấp: trả lời grounded, ít "sáng tác"
DEFAULT_MAX_TOKENS = 2000

_OLLAMA_CACHE: dict = {"t": 0.0, "v": False, "models": []}

_USAGE: dict = {"total_calls": 0, "total_prompt_tokens": 0,
                "total_completion_tokens": 0, "total_cost_usd": 0.0, "by_provider": {}}
_USAGE_LOCK = Lock()


class LLMError(RuntimeError):
    """Lỗi gọi LLM khi đã cố hết retry (thông báo luôn CHE API key)."""


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    retries: int = 0


def mask_key(value: str) -> str:
    """Che API key trong mọi chuỗi để log/hiển thị: sk-abcdef1234 -> sk-***1234."""
    v = str(value or "")
    if len(v) <= 8:
        return "sk-***"
    return f"{v[:3]}***{v[-4:]}"


def _safe_err_text(exc: BaseException) -> str:
    """Chuỗi lỗi an toàn khi log: che mọi key hiện cấu hình nếu vô tình xuất hiện."""
    text = f"{type(exc).__name__}: {exc}"
    for key in (api_key("deepseek"), api_key("openai")):
        if key:
            text = text.replace(key, mask_key(key))
    return text


def api_key(provider: str) -> Optional[str]:
    """Key cho provider (chỉ deepseek/openai dùng key; ollama không có)."""
    if provider == "deepseek":
        return os.environ.get("DEEPSEEK_API_KEY") or None
    if provider == "openai":
        return os.environ.get("OPENAI_API_KEY") or None
    return None


def default_model(provider: str) -> str:
    env_map = {"deepseek": "DEEPSEEK_MODEL", "openai": "OPENAI_MODEL",
               "ollama": "OLLAMA_MODEL"}
    return os.environ.get(env_map[provider]) or DEFAULT_MODELS[provider]


def base_url(provider: str) -> str:
    env_map = {"deepseek": "DEEPSEEK_BASE_URL", "openai": "OPENAI_BASE_URL",
               "ollama": "OLLAMA_BASE_URL"}
    value = os.environ.get(env_map[provider]) or DEFAULT_BASE_URLS.get(
        provider, "http://localhost:11434")
    parts = urllib.parse.urlsplit(value)
    if parts.scheme not in ("http", "https") or parts.username is not None or parts.password is not None:
        raise LLMError(f"{env_map[provider]} must be an http(s) URL without embedded credentials")
    # Cloud API keys are sent to this origin: plaintext is only tolerable for a local proxy.
    if (provider in ("deepseek", "openai") and parts.scheme != "https"
            and (parts.hostname or "") not in ("localhost", "127.0.0.1", "::1")):
        raise LLMError(f"{env_map[provider]} must use https:// (or a localhost proxy)")
    return value


def timeout_for(provider: str, stream: bool) -> float:
    name = 'DEEPSEEK_STREAM_TIMEOUT_S' if stream else 'DEEPSEEK_TIMEOUT_S'
    if provider == 'ollama' and 'OLLAMA_TIMEOUT' in os.environ:
        name = 'OLLAMA_TIMEOUT'
    try:
        value = float(os.environ.get(name, '240' if stream else '90'))
    except ValueError as exc:
        raise LLMError(f'{name} must be numeric') from exc
    if not math.isfinite(value) or value <= 0:
        raise LLMError(f'{name} must be finite and positive')
    return value


# ------------------------------- Ollama layer ------------------------------- #


def ollama_reachable() -> bool:
    """Probe /api/tags với TTL 30s — tránh treo khi cấu hình trỏ tới Ollama không chạy."""
    now = time.time()
    if now - _OLLAMA_CACHE.get("t", 0) > 30:
        base = base_url("ollama").rstrip("/")
        try:
            with urllib.request.urlopen(base + "/api/tags", timeout=3) as r:
                data = json.loads(r.read())
            _OLLAMA_CACHE["models"] = [m.get("name", "") for m in data.get("models", [])]
            _OLLAMA_CACHE["v"] = True
        except Exception:
            _OLLAMA_CACHE["models"] = []
            _OLLAMA_CACHE["v"] = False
        _OLLAMA_CACHE["t"] = now
    return _OLLAMA_CACHE["v"]


def ollama_model() -> str:
    """Giữ model được chỉ định; chỉ tự chọn model khi OLLAMA_MODEL chưa đặt."""
    env_model = os.environ.get("OLLAMA_MODEL")
    if env_model:
        return env_model
    ollama_reachable()
    models = _OLLAMA_CACHE.get("models", [])
    if not models:
        return DEFAULT_MODELS["ollama"]
    for pref in ("qwen2.5:3b", "qwen2.5:1.5b"):
        if pref in models:
            return pref
    return next((m for m in models if "qwen2.5" in m), models[0])


def _ollama_request(messages, *, stream: bool, num_predict: int,
                    temperature: float, output_schema: dict | None = None) -> urllib.request.Request:
    payload = {
        "model": ollama_model(),
        "messages": messages,
        "stream": stream,
        "keep_alive": "2h",
        "options": {"num_predict": int(num_predict), "temperature": float(temperature)},
    }
    if output_schema is not None:
        payload["format"] = output_schema
    return urllib.request.Request(
        base_url("ollama").rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"},
    )


def ollama_chat(messages, *, num_predict: int = 384, temperature: float = 0.5,
                output_schema: dict | None = None) -> str:
    with _sync_runner() as runner:
        return runner.run(_achat_ollama(messages, num_predict=num_predict,
            temperature=temperature, output_schema=output_schema))


async def _achat_ollama(messages, *, num_predict=384, temperature=.5, output_schema=None,
                        deadline=None):
    import httpx
    if deadline is None:
        deadline = time.monotonic() + timeout_for('ollama', stream=False)
    req = _ollama_request(messages, stream=False, num_predict=num_predict,
                          temperature=temperature, output_schema=output_schema)
    try:
        timeout_s = _remaining(deadline)
        async with asyncio.timeout(timeout_s):
            async with httpx.AsyncClient(timeout=timeout_s, trust_env=False) as client:
                response = await client.post(req.full_url, content=req.data,
                                             headers={'Content-Type': 'application/json'})
                response.raise_for_status()
                data = response.json()
        if not isinstance(data, dict) or data.get('error') or data.get('done') is not True:
            raise LLMError('Invalid or incomplete Ollama completion')
        if data.get('done_reason') not in (None, 'stop'):
            raise LLMError('Incomplete Ollama text completion')
        message = data.get('message')
        if not isinstance(message, dict) or not isinstance(message.get('content'), str):
            raise LLMError('Invalid Ollama text completion')
        return message['content'].strip()
    except Exception as exc:
        raise LLMError(f'ollama chat failed ({_safe_err_text(exc)})') from exc


def _ollama_delta(obj) -> str:
    if not isinstance(obj, dict) or obj.get('error'):
        raise LLMError('Invalid Ollama stream event')
    if 'done' in obj and not isinstance(obj['done'], bool):
        raise LLMError('Invalid Ollama completion flag')
    piece = (obj.get("message") or {}).get("content", "")
    if not isinstance(piece, str):
        raise LLMError('Invalid Ollama text delta')
    if obj.get('done') and obj.get('done_reason') not in (None, 'stop'):
        raise LLMError('Incomplete Ollama text completion')
    return piece


async def _astream_ollama(messages, *, num_predict=384, temperature=.5, output_schema=None,
                          deadline=None):
    import httpx
    if deadline is None:
        deadline = time.monotonic() + timeout_for('ollama', stream=True)
    req = _ollama_request(messages, stream=True, num_predict=num_predict,
                          temperature=temperature, output_schema=output_schema)
    try:
        async with httpx.AsyncClient(timeout=_remaining(deadline), trust_env=False) as client:
            context = client.stream('POST', req.full_url, content=req.data,
                                    headers={'Content-Type': 'application/json'})
            response = await _before_deadline(deadline, context.__aenter__())
            try:
                response.raise_for_status()
                saw_done = False
                async with aclosing(_ollama_lines(response)) as lines:
                    while True:
                        try:
                            raw = await _before_deadline(deadline, anext(lines))
                        except StopAsyncIteration:
                            break
                        if not raw.strip():
                            continue
                        if saw_done:
                            raise LLMError("Received Ollama stream record after completion")
                        try:
                            obj = json.loads(raw)
                        except ValueError as exc:
                            raise LLMError('Malformed Ollama stream JSON') from exc
                        piece = _ollama_delta(obj)
                        if piece:
                            yield piece
                        saw_done = obj.get('done') is True
                if not saw_done:
                    raise LLMError('Ollama stream ended without completion')
            finally:
                await context.__aexit__(None, None, None)
    except Exception as exc:
        raise LLMError(f'ollama stream failed ({_safe_err_text(exc)})') from exc


# --------------------------- Provider orchestration --------------------------- #


def local_only() -> bool:
    """True when cloud providers are forbidden, even if API keys exist."""
    flag = str(os.environ.get("ITLR_LLM_LOCAL_ONLY", "")).lower()
    if flag in ("1", "true", "yes", "on"):
        return True
    # An explicit USE_OLLAMA=1 is an operator instruction to stay local.
    return str(os.environ.get("USE_OLLAMA", "")).lower() in ("1", "true", "yes", "on")


def _configured_provider() -> str:
    if local_only():
        return "ollama"
    if api_key("deepseek"):
        return "deepseek"
    if api_key("openai"):
        return "openai"
    if str(os.environ.get("USE_OLLAMA", "")).lower() in ("0", "false", "no"):
        return "none"
    return "ollama"


def provider_status() -> str:
    """Provider đang được cấu hình: 'deepseek' | 'openai' | 'ollama' | 'none'."""
    provider = _configured_provider()
    if provider == "ollama" and not ollama_reachable():
        return "none"
    return provider


def llm_available() -> bool:
    """Có LLM dùng được không (DeepSeek/OpenAI key cấu hình, hay Ollama đang chạy)."""
    return provider_status() != "none"


def reset_cache() -> None:
    """Xóa cache probe Ollama + usage (dùng cho test / admin reload)."""
    global _OLLAMA_CACHE, _USAGE
    _OLLAMA_CACHE = {"t": 0.0, "v": False, "models": []}
    with _USAGE_LOCK:
        _USAGE = {"total_calls": 0, "total_prompt_tokens": 0,
                  "total_completion_tokens": 0, "total_cost_usd": 0.0,
                  "by_provider": {}}


def _record_usage(provider: str, prompt_tokens: int, completion_tokens: int) -> float:
    price = PRICE_PER_1M.get(provider, {"input": 0.0, "output": 0.0})
    cost = round(prompt_tokens / 1e6 * price["input"]
                 + completion_tokens / 1e6 * price["output"], 8)
    with _USAGE_LOCK:
        _USAGE["total_calls"] += 1
        _USAGE["total_prompt_tokens"] += int(prompt_tokens)
        _USAGE["total_completion_tokens"] += int(completion_tokens)
        _USAGE["total_cost_usd"] = round(_USAGE["total_cost_usd"] + cost, 8)
        bucket = _USAGE["by_provider"].setdefault(
            provider, {"calls": 0, "prompt": 0, "completion": 0, "cost_usd": 0.0})
        bucket["calls"] += 1
        bucket["prompt"] += int(prompt_tokens)
        bucket["completion"] += int(completion_tokens)
        bucket["cost_usd"] = round(bucket["cost_usd"] + cost, 8)
    return cost


def usage_snapshot() -> dict:
    with _USAGE_LOCK:
        return {
            "total_calls": _USAGE["total_calls"],
            "total_prompt_tokens": _USAGE["total_prompt_tokens"],
            "total_completion_tokens": _USAGE["total_completion_tokens"],
            "total_cost_usd": _USAGE["total_cost_usd"],
            "by_provider": {provider: dict(usage)
                            for provider, usage in _USAGE["by_provider"].items()},
        }


def trim_messages(messages: list, char_budget: int = 16000) -> list:
    """Trim hội thoại về ngân sách ~token (1 token ~= 4 ký tự).

    Bảo toàn: system (đã giữ làm head) luôn giữ; ưu tiên các lượt MỚI NHẤT.
    """
    if not messages:
        return []
    head = messages[:1] if messages[0].get("role") == "system" else []
    rest = messages[len(head):]
    budget = char_budget - sum(len(m.get("content", "")) for m in head)
    picked: list = []
    for msg in reversed(rest):
        content = msg.get("content", "")
        if budget - len(content) < 0 and picked:
            break
        budget -= len(content)
        picked.append(msg)
    picked.reverse()
    return head + picked


def _make_client(provider: str, api_key_value: str, timeout_s: float):
    """Tạo OpenAI-compatible client. Tách hàm để test thay bằng mock.

    max_retries=0: tự quản retry ở tầng chat()/stream() (đồng nhất giữa provider).
    """
    from openai import AsyncOpenAI

    return AsyncOpenAI(api_key=api_key_value, base_url=base_url(provider),
                  timeout=timeout_s, max_retries=0)


def _completions_kwargs(provider: str, messages, *, stream: bool,
                        temperature: float, max_tokens: int) -> dict:
    kwargs = {
        "model": default_model(provider),
        "messages": messages,
        "temperature": float(temperature),
        "max_tokens": int(max_tokens),
        "stream": bool(stream),
    }
    if provider == "deepseek":
        thinking = os.environ.get("DEEPSEEK_THINKING", "disabled").strip().lower()
        if thinking not in {"enabled", "disabled"}:
            raise LLMError("DEEPSEEK_THINKING must be enabled or disabled")
        # Short agent completions need their token budget for the final answer.
        # Do not inherit a provider-side reasoning default that can consume it.
        kwargs["extra_body"] = {"thinking": {"type": thinking}}
    return kwargs


def _retries() -> int:
    try:
        return max(1, int(os.environ.get("DEEPSEEK_RETRIES", DEFAULT_RETRIES)))
    except ValueError as exc:
        raise LLMError('DEEPSEEK_RETRIES must be an integer') from exc


def _retryable(exc: BaseException) -> bool:
    """Only transient transport/timeout/429/5xx failures deserve another provider call."""
    name = type(exc).__name__.lower()
    if isinstance(exc, OSError) or "timeout" in name or "connection" in name:
        return True
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
    try:
        status = int(status) if status is not None else None
    except (TypeError, ValueError):
        status = None
    return status == 429 or (status is not None and 500 <= status < 600)


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise LLMError("LLM request exceeded its total deadline")
    return left


def _validate_text_completion(choice) -> None:
    reason = getattr(choice, 'finish_reason', None)
    if reason not in (None, 'stop'):
        raise LLMError(f'Incomplete text completion ({reason})')


def _sync_runner():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.Runner()
    raise LLMError("Sync LLM calls cannot run inside an event loop; use achat/astream")


def _sync_iter(events):
    # Run each async step on this caller thread. Closing cancels transport I/O;
    # no background SDK worker survives a timeout or an abandoned iterator.
    with _sync_runner() as runner:
        try:
            while True:
                try:
                    piece = runner.run(anext(events))
                except StopAsyncIteration:
                    return
                yield piece
        finally:
            runner.run(events.aclose())


def chat(messages, *, track_usage: "str | None" = None,
         temperature: float = DEFAULT_TEMPERATURE,
         max_tokens: int = DEFAULT_MAX_TOKENS,
         char_budget: int = 16000, output_schema: dict | None = None) -> LLMResult:
    """Synchronous generation; async callers must await achat instead."""
    with _sync_runner() as runner:
        return runner.run(achat(messages, track_usage=track_usage, temperature=temperature,
            max_tokens=max_tokens, char_budget=char_budget, output_schema=output_schema))


def stream(messages, *, temperature: float = DEFAULT_TEMPERATURE,
           max_tokens: int = DEFAULT_MAX_TOKENS,
           char_budget: int = 16000, output_schema: dict | None = None) -> Iterator[str]:
    """Synchronous stream over the same cancellable transport as astream."""
    yield from _sync_iter(astream(messages, temperature=temperature, max_tokens=max_tokens,
                                 char_budget=char_budget, output_schema=output_schema))


async def _before_deadline(deadline, operation):
    # Apply to every blocking await, including anext: SSE heartbeats and partial
    # NDJSON must never reset the request-wide budget. Works across sync yields too.
    timeout = asyncio.timeout(max(0., deadline - time.monotonic()))
    try:
        async with timeout:
            return await operation
    except TimeoutError as exc:
        if timeout.expired():
            raise LLMError('LLM request exceeded its total deadline') from exc
        raise


async def _discover_provider(*, stream):
    started = time.monotonic()
    deadline = started + timeout_for(_configured_provider(), stream)
    provider = await _before_deadline(deadline, asyncio.to_thread(provider_status))
    if provider == "none":
        raise LLMError("chưa cấu hình LLM (key trống và Ollama không chạy)")
    return provider, min(deadline, started + timeout_for(provider, stream))


async def achat(messages, *, track_usage=None, temperature=DEFAULT_TEMPERATURE,
                max_tokens=DEFAULT_MAX_TOKENS, char_budget=16000, output_schema=None):
    provider, deadline = await _discover_provider(stream=False)
    messages = trim_messages(messages, char_budget=char_budget)
    if provider == "ollama":
        text = await _achat_ollama(messages, num_predict=max_tokens, temperature=temperature,
                                   output_schema=output_schema, deadline=deadline)
        return LLMResult(text=text, provider=provider, model=ollama_model())
    backoff = DEFAULT_BACKOFF_S
    for attempt in range(1, _retries() + 1):
        try:
            async with _make_client(provider, api_key(provider) or "", _remaining(deadline)) as client:
                resp = await _before_deadline(deadline, client.chat.completions.create(
                    **_completions_kwargs(provider, messages, stream=False,
                                          temperature=temperature, max_tokens=max_tokens)))
                choice = resp.choices[0]
                _validate_text_completion(choice)
                if getattr(choice, 'finish_reason', None) != 'stop':
                    raise LLMError('Missing completion confirmation')
                usage = getattr(resp, 'usage', None)
                prompt = getattr(usage, 'prompt_tokens', 0) or 0
                completion = getattr(usage, 'completion_tokens', 0) or 0
                cost = _record_usage(provider, prompt, completion)
                logger.info('llm chat ok provider=%s model=%s attempt=%d tokens=%d cost=%.6f',
                            provider, default_model(provider), attempt, prompt + completion, cost)
                return LLMResult(text=(choice.message.content or '').strip(), provider=provider,
                    model=default_model(provider), prompt_tokens=prompt, completion_tokens=completion,
                    total_tokens=getattr(usage, 'total_tokens', 0) or prompt + completion,
                    cost_usd=cost, retries=attempt - 1)
        except Exception as exc:
            if attempt == _retries() or not _retryable(exc) or time.monotonic() >= deadline:
                raise LLMError(f"{provider} chat thất bại sau {attempt} lần thử ({_safe_err_text(exc)})") from exc
            await _before_deadline(deadline, asyncio.sleep(min(backoff, _remaining(deadline))))
            backoff *= 2
    raise LLMError('Generation unavailable')


async def _ollama_lines(response):
    # httpx.aiter_lines replaces corrupt UTF-8; provider text must remain strict.
    decoder = codecs.getincrementaldecoder("utf-8")()
    pending = ""
    async for chunk in response.aiter_bytes():
        pending += decoder.decode(chunk)
        while "\n" in pending:
            line, pending = pending.split("\n", 1)
            yield line
    pending += decoder.decode(b"", final=True)
    if pending:
        yield pending


async def astream(messages, *, temperature: float = DEFAULT_TEMPERATURE,
                  max_tokens: int = DEFAULT_MAX_TOKENS, char_budget: int = 16000,
                  output_schema: dict | None = None) -> AsyncIterator[str]:
    """Cancellation-safe generation with one total provider deadline."""
    provider, deadline = await _discover_provider(stream=True)
    messages = trim_messages(messages, char_budget=char_budget)
    if provider == 'ollama':
        async with aclosing(_astream_ollama(messages, num_predict=max_tokens,
                temperature=temperature, output_schema=output_schema, deadline=deadline)) as events:
            async for piece in events:
                yield piece
        return
    got_any = False
    backoff = DEFAULT_BACKOFF_S
    for attempt in range(1, _retries() + 1):
        saw_stop = False
        try:
            async with _make_client(provider, api_key(provider) or "", _remaining(deadline)) as client:
                response = await _before_deadline(deadline, client.chat.completions.create(
                    **_completions_kwargs(provider, messages, stream=True,
                                          temperature=temperature, max_tokens=max_tokens)))
                async with response:
                    events = aiter(response)
                    while True:
                        try:
                            chunk = await _before_deadline(deadline, anext(events))
                        except StopAsyncIteration:
                            break
                        if not chunk.choices:
                            continue
                        if saw_stop:
                            raise LLMError('Received stream choice after completion')
                        choice = chunk.choices[0]
                        _validate_text_completion(choice)
                        saw_stop = getattr(choice, 'finish_reason', None) == 'stop'
                        if choice.delta.content:
                            got_any = True
                            yield choice.delta.content
            if not saw_stop:
                raise LLMError('Missing stream completion confirmation')
            return
        except Exception as exc:
            if got_any or attempt == _retries() or not _retryable(exc) or time.monotonic() >= deadline:
                raise LLMError(f'{provider} stream failed ({_safe_err_text(exc)})') from exc
            if backoff <= STREAM_RETRY_MAX_BACKOFF:
                await _before_deadline(deadline, asyncio.sleep(min(backoff, _remaining(deadline))))
            backoff *= 2
