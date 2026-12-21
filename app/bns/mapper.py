"""IPC → BNS lookup. Answers come only from the hand-compiled table in app/data/ipc_bns.json; never an LLM."""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "ipc_bns.json"
_NOISE = re.compile(r"\b(ipc|i\.p\.c\.?|section|sec\.?|u/s|s)\b|आईपीसी|धारा|की|[\s\-–.]", re.IGNORECASE)
_DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")
_LETTERS = (("बी", "B"), ("ए", "A"))   # 498-ए, 120-बी
_SECTION = re.compile(r"^\d{1,3}[A-Z]{0,2}$")


@dataclass(frozen=True)
class Mapping:
    ipc: str
    ipc_title: str
    bns: str
    bns_title: str
    change_en: str
    change_hi: str


def normalize(query: str) -> str:
    """'IPC 498-A' / '498a' / 'धारा ४२०' / '420 आईपीसी' / 's. 420' / 'u/s 34' → '498A' / '420' / '420' / '34'."""
    key = _NOISE.sub("", (query or "").translate(_DEVANAGARI))
    for hi, en in _LETTERS:
        key = key.replace(hi, en)
    return key.upper()


@lru_cache
def _table() -> tuple[dict[str, Mapping], str]:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    fields = Mapping.__dataclass_fields__
    return {e["ipc"]: Mapping(**{k: e[k] for k in fields}) for e in data["entries"]}, data["source"]


def source() -> str:
    return _table()[1]


def lookup_ipc(query: str) -> Mapping | None:
    key = normalize(query)
    if not _SECTION.match(key):
        return None
    return _table()[0].get(key)
