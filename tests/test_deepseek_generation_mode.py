"""Bounded generation must not inherit the provider's thinking default."""
import pytest
from itlr.chatbot import llm_client

@pytest.mark.parametrize('stream', [False, True])
def test_deepseek_generation_explicitly_disables_thinking(monkeypatch, stream):
    monkeypatch.delenv('DEEPSEEK_THINKING', raising=False)
    kwargs = llm_client._completions_kwargs('deepseek', [], stream=stream, temperature=.3, max_tokens=500)
    assert kwargs['extra_body'] == {'thinking': {'type': 'disabled'}}

@pytest.mark.parametrize('mode', ['enabled', 'disabled'])
def test_deepseek_thinking_opt_in(monkeypatch, mode):
    monkeypatch.setenv('DEEPSEEK_THINKING', mode)
    kwargs = llm_client._completions_kwargs('deepseek', [], stream=False, temperature=.3, max_tokens=500)
    assert kwargs['extra_body']['thinking']['type'] == mode


def test_invalid_deepseek_thinking_fails_before_provider_call(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_THINKING', 'typo')
    with pytest.raises(llm_client.LLMError, match='DEEPSEEK_THINKING'):
        llm_client._completions_kwargs('deepseek', [], stream=False, temperature=.3, max_tokens=500)


def test_openai_does_not_receive_deepseek_parameters(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_THINKING', 'typo')
    kwargs = llm_client._completions_kwargs('openai', [], stream=False, temperature=.3, max_tokens=500)
    assert 'extra_body' not in kwargs
