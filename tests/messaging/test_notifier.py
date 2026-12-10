from urllib.parse import unquote

import httpx
import pytest
import respx

from app.messaging.notifier import (Delivery, Notifier, Recipient, TelegramChannel, TelegramError,
                                    WhatsAppLinkChannel)

API = "https://api.telegram.org/botTOK"


def test_whatsapp_link_with_phone():
    url = WhatsAppLinkChannel().link("919829012345", "नमस्ते जी & ok")
    assert url.startswith("https://wa.me/919829012345?text=")
    assert unquote(url.split("text=", 1)[1]) == "नमस्ते जी & ok"
    assert " " not in url and "&" not in url.split("text=", 1)[1]


def test_whatsapp_link_without_phone():
    assert WhatsAppLinkChannel().link(None, "hi").startswith("https://wa.me/?text=")


@respx.mock
def test_telegram_send_posts_message():
    route = respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
    TelegramChannel("TOK", httpx.Client()).send(42, "hello")
    import json
    assert json.loads(route.calls[0].request.content) == {"chat_id": 42, "text": "hello"}


@respx.mock
def test_telegram_send_document():
    route = respx.post(f"{API}/sendDocument").mock(return_value=httpx.Response(200, json={"ok": True}))
    TelegramChannel("TOK", httpx.Client()).send_document(42, "draft.docx", b"PK..", "caption")
    body = route.calls[0].request.content
    assert b"draft.docx" in body and b"PK.." in body and b"caption" in body


@respx.mock
@pytest.mark.parametrize("resp", [httpx.Response(403, json={"ok": False, "description": "blocked"}),
                                  httpx.Response(200, json={"ok": False, "description": "bad"})])
def test_telegram_errors_raise(resp):
    respx.post(f"{API}/sendMessage").mock(return_value=resp)
    with pytest.raises(TelegramError):
        TelegramChannel("TOK", httpx.Client()).send(42, "x")


@respx.mock
def test_telegram_network_error_raises():
    respx.post(f"{API}/sendMessage").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(TelegramError):
        TelegramChannel("TOK", httpx.Client()).send(42, "x")


def _r(channel="telegram", chat=42, phone="919829012345"):
    return Recipient(name="Suresh", phone=phone, telegram_chat_id=chat, preferred_channel=channel)


@respx.mock
def test_notifier_telegram_sent():
    respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True}))
    d = Notifier(TelegramChannel("TOK", httpx.Client())).send(_r(), "hello")
    assert d == Delivery(channel="telegram", status="sent")


@respx.mock
def test_notifier_telegram_failure_falls_back_to_link():
    respx.post(f"{API}/sendMessage").mock(return_value=httpx.Response(403, json={"ok": False}))
    d = Notifier(TelegramChannel("TOK", httpx.Client())).send(_r(), "hello")
    assert d.channel == "whatsapp_link" and d.status == "link"
    assert d.url.startswith("https://wa.me/919829012345?text=")
    assert d.error


def test_notifier_whatsapp_preferred_returns_link():
    d = Notifier(None).send(_r(channel="whatsapp"), "hello")
    assert d.channel == "whatsapp_link" and d.status == "link" and d.error is None
    assert d.url.startswith("https://wa.me/919829012345?text=")


def test_notifier_telegram_preferred_but_unlinked_gives_link():
    d = Notifier(TelegramChannel("TOK", httpx.Client())).send(_r(chat=None), "hello")
    assert d.status == "link" and d.url.startswith("https://wa.me/")


def test_notifier_without_telegram_channel_gives_link():
    d = Notifier(None).send(_r(), "hello")
    assert d.status == "link"


def test_notifier_normalizes_phone_in_link():
    d = Notifier(None).send(_r(channel="whatsapp", phone="+91 98290 12345"), "x")
    assert d.url.startswith("https://wa.me/919829012345?text=")


def test_get_notifier_uses_telegram_only_when_token_set():
    from app.config import Settings
    from app.deps import get_notifier
    assert get_notifier(Settings(telegram_bot_token="")).telegram is None
    assert isinstance(get_notifier(Settings(telegram_bot_token="TOK")).telegram, TelegramChannel)


@respx.mock
def test_telegram_download_gets_file_path_then_bytes():
    get_file = respx.post(f"{API}/getFile").mock(return_value=httpx.Response(
        200, json={"ok": True, "result": {"file_id": "F1", "file_path": "voice/file_7.oga"}}))
    respx.get("https://api.telegram.org/file/botTOK/voice/file_7.oga").mock(
        return_value=httpx.Response(200, content=b"OggS-bytes"))
    assert TelegramChannel("TOK", httpx.Client()).download("F1") == b"OggS-bytes"
    import json
    assert json.loads(get_file.calls[0].request.content) == {"file_id": "F1"}


@respx.mock
def test_telegram_download_failure_raises_without_token():
    respx.post(f"{API}/getFile").mock(return_value=httpx.Response(
        200, json={"ok": True, "result": {"file_path": "voice/x.oga"}}))
    respx.get("https://api.telegram.org/file/botTOK/voice/x.oga").mock(return_value=httpx.Response(404))
    with pytest.raises(TelegramError) as e:
        TelegramChannel("TOK", httpx.Client()).download("F1")
    assert "TOK" not in str(e.value)


@respx.mock
def test_telegram_set_commands_posts_menu_per_language():
    route = respx.post(f"{API}/setMyCommands").mock(return_value=httpx.Response(200, json={"ok": True}))
    TelegramChannel("TOK", httpx.Client()).set_commands([("today", "Today's cases")], language_code="hi")
    import json
    assert json.loads(route.calls[0].request.content) == {
        "commands": [{"command": "today", "description": "Today's cases"}], "language_code": "hi"}
