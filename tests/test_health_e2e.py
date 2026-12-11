from src.main import ChatInput


def test_chat_request_contract():
    payload = ChatInput(message="Explain the standard password reset policy.", session_id="test")
    assert payload.force_refresh is False
