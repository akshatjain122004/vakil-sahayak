import pytest

from app.sections.corpus import get, index_text, known, load, normalize_ref, section_key, sources


def test_all_bns_sections_and_ni_138():
    s = load()
    assert sum(1 for k in s if k.startswith("BNS ")) == 358
    assert "NI 138" in s and len(s) == 359
    assert all(sec.heading.strip() and sec.text.strip() for sec in s.values())


@pytest.mark.parametrize("ref,heading", [
    ("BNS 318", "Cheating"), ("BNS 303", "Theft"), ("BNS 115", "Voluntarily causing hurt"),
    ("BNS 351", "Criminal intimidation"), ("BNS 316", "Criminal breach of trust"),
    ("BNS 64", "Punishment for rape"), ("BNS 329", "Criminal trespass and house-trespass"),
    ("BNS 85", "Husband or relative of husband of a woman subjecting her to cruelty"),
    ("BNS 74", "Assault or use of criminal force to woman with intent to outrage her modesty"),
    ("NI 138", "Dishonour of cheque for insufficiency, etc., of funds in the account"),
])
def test_spot_check_headings(ref, heading):
    assert get(ref).heading == heading


def test_spot_check_text_word_for_word():
    assert ("by deceiving any person, fraudulently or dishonestly induces the person so deceived to deliver "
            "any property") in get("BNS 318").text
    assert get("BNS 318").subsections == ("1", "2", "3", "4")


@pytest.mark.parametrize("raw,canon", [("BNS 318(4)", "BNS 318(4)"), ("bns 318 (4)", "BNS 318(4)"),
                                       ("BNS  318", "BNS 318"), ("NI 138", "NI 138"), ("ni 138", "NI 138")])
def test_normalize_ref_accepts(raw, canon):
    assert normalize_ref(raw) == canon


@pytest.mark.parametrize("raw", ["IPC 420", "318", "BNS 999", "BNS 318(9)", "BNS 2(1)(a)", "NI 139", "", "BNS"])
def test_normalize_ref_rejects(raw):
    assert normalize_ref(raw) is None and not known(raw)


def test_section_key_and_get_subsection():
    assert section_key("BNS 318(4)") == "BNS 318"
    assert get("BNS 318(4)") is get("BNS 318")


def test_index_text_compact():
    idx = index_text()
    assert "BNS 318 — Cheating" in idx and idx.strip().endswith("NI 138 — " + get("NI 138").heading)
    assert len(idx.splitlines()) == 359 and len(idx) < 32_000   # ≈ under 8k tokens


def test_sources_recorded():
    assert {s["act"] for s in sources()} == {"BNS", "NI"} and all(s["url"].startswith("https://") for s in sources())
