"""Goal-specific assistant guidance must not guess a topic or language."""
from itlr.chatbot.chatbot import EducationalChatbot


class Bot(EducationalChatbot):
    def __init__(self):
        self.vocab = {}

    def _quick_resources(self, *args, **kwargs):
        return [{"item_id": 1, "title": "Python basics", "topics": "python",
                 "origin": "crawl:python", "link": "https://docs.python.org/3/"}]


def test_unknown_learning_goal_clarifies_instead_of_unrelated_python_path():
    result = Bot()._learning_path_result('Lộ trình học công nghệ XyzUnknown')
    assert result['intent'] == 'clarify'
    assert result['sources'] == []
    assert 'Python basics' not in result['response']


def test_deployment_goal_starts_from_existing_application():
    result = Bot()._learning_path_result('Tôi muốn thực hành deploy ứng dụng Node.js có sẵn')
    assert result['intent'] == 'learning_path'
    assert 'ứng dụng có sẵn' in result['response']
    assert 'rollback' in result['response'].lower()
    assert 'FastAPI' not in result['response']
    assert result['answer_provenance'] == 'template'
    assert not result['sources']


def test_deployment_goal_uses_same_guidance_in_prepare():
    mode, result = Bot()._prepare('Tôi muốn thực hành deploy ứng dụng có sẵn')
    assert mode == 'final'
    assert result['intent'] == 'learning_path'
    assert 'ứng dụng có sẵn' in result['response']


def test_javascript_typeerror_does_not_get_python_traceback_instructions():
    result = Bot()._answer_debug({}, '', "Node.js TypeError: Cannot read properties of undefined (reading 'map')", [])
    assert 'traceback' not in result['response'].lower()
    assert 'repr(' not in result['response']
    assert 'stack trace' in result['response'].lower()
    assert 'không thực thi code' in result['response']


def test_unrecognized_error_asks_for_runtime_and_minimal_evidence():
    result = Bot()._answer_debug({}, '', 'Ứng dụng bị lỗi khi chạy', [])
    assert 'ngôn ngữ' in result['response']
    assert 'repr(' not in result['response']
    assert 'secret' in result['response'].lower()
