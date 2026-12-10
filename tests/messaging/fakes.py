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


OGG = b"OggS\x00fake-voice-note"


class FakeTelegramFiles(FakeTelegram):
    """FakeTelegram that also serves downloads: file_id → bytes."""

    def __init__(self, files: dict[str, bytes] | None = None, fail: bool = False):
        super().__init__(fail=fail)
        self.files = files if files is not None else {"voice-1": OGG}
        self.downloads: list[str] = []

    def download(self, file_id: str) -> bytes:
        self.downloads.append(file_id)
        if file_id not in self.files:
            raise TelegramError("getFile: HTTP 400 Bad Request: file not found")
        return self.files[file_id]
