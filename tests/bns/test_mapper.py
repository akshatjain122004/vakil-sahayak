import json
from pathlib import Path

import pytest

from app.bns.mapper import DATA_FILE, lookup_ipc, normalize

REQUIRED = ["34", "120B", "302", "304", "304B", "307", "323", "324", "325", "326", "354", "363", "376", "379",
            "380", "392", "406", "409", "411", "420", "427", "447", "448", "467", "468", "471", "498A", "504",
            "506", "509"]


@pytest.mark.parametrize("query,bns", [
    ("IPC 420", "318(4)"), ("302", "103(1)"), ("498-A", "85"), ("धारा 379", "303(2)"),
    ("IPC 498-A", "85"), ("498a", "85"), ("धारा 420", "318(4)"), ("Section 120-B", "61(2)"),
    ("sec. 304B", "80"), ("u/s 34", "3(5)"), ("  ipc  506 ", "351(2)/(3)"),
    ("IPC 170", "204"),   # added for the section finder test set (Task 21), CAPT table p.22
    ("420 आईपीसी", "318(4)"), ("धारा ४२०", "318(4)"), ("s. 420", "318(4)"), ("S 302", "103(1)"),
    ("आईपीसी की धारा ४९८-ए", "85"), ("४९८A", "85"),
])
def test_lookup(query, bns):
    assert lookup_ipc(query).bns == bns


def test_normalize():
    assert normalize("IPC 498-A") == normalize("498a") == "498A"
    assert normalize("धारा 420") == "420"


def test_unknown_section():
    assert lookup_ipc("9999") is None
    assert lookup_ipc("") is None
    assert lookup_ipc("murder") is None


def test_data_file_schema():
    data = json.loads(Path(DATA_FILE).read_text(encoding="utf-8"))
    assert data["source"].strip() and data["compiled_on"].strip()
    entries = data["entries"]
    assert len(entries) >= 50
    fields = ["ipc", "ipc_title", "bns", "bns_title", "change_en", "change_hi"]
    for e in entries:
        for f in fields:
            assert isinstance(e.get(f), str) and e[f].strip(), (e.get("ipc"), f)
    ipcs = [e["ipc"] for e in entries]
    assert len(ipcs) == len(set(ipcs))
    assert set(REQUIRED) <= set(ipcs)


def test_page_shows_result_source_and_not_in_table(client):
    html = client.get("/bns", params={"q": "IPC 420"}).text
    assert "318(4)" in html and "Cheating" in html
    assert "Source: official correspondence table — verify before relying" in html
    assert "not in table" in client.get("/bns", params={"q": "9999"}).text
    assert client.get("/bns").status_code == 200


def test_s_alone_is_not_a_section():
    assert lookup_ipc("s") is None and lookup_ipc("s.") is None
