from src.llm.check import check
from src.utils.config import Settings


def test_mock_mode_is_reported():
    ok, lines = check(Settings())
    assert not ok and "mock" in lines[-1]


def test_server_down_is_reported():
    ok, lines = check(Settings(llm_provider="ollama", ollama_base_url="http://127.0.0.1:1"))
    assert not ok and "não responde" in lines[-1]
