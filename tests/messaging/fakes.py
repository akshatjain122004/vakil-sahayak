from app.messaging.notifier import TelegramError


class FakeTelegram:
    """Records what the bot would send. fail=True makes every send raise TelegramError."""

    def __init__(self, fail: bool = False):
        self.sent: list[tuple[int, str]] = []
        self.documents: list[tuple[int, str, bytes, str]] = []
        self.fail = fail

    def send(self, chat_id: int, text: str) -> None:
        if self.fail:
            raise TelegramError("sendMessage: HTTP 403 Forbidden")
        self.sent.append((chat_id, text))

    def send_document(self, chat_id: int, filename: str, data: bytes, caption: str) -> None:
        self.documents.append((chat_id, filename, data, caption))
