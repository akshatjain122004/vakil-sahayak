import pytest

from app.drafting.amount import amount_in_words, format_inr


def test_format_inr():
    assert format_inr(250000) == "₹2,50,000"
    assert format_inr(10000000) == "₹1,00,00,000"
    assert format_inr(999) == "₹999"
    assert format_inr(1000) == "₹1,000"


def test_words_en():
    assert amount_in_words(250000, "en") == "Two Lakh Fifty Thousand Rupees Only"
    assert amount_in_words(10000000, "en") == "One Crore Rupees Only"
    assert amount_in_words(1050, "en") == "One Thousand Fifty Rupees Only"
    assert amount_in_words(115, "en") == "One Hundred Fifteen Rupees Only"


def test_words_hi():
    assert amount_in_words(250000, "hi") == "दो लाख पचास हज़ार रुपये मात्र"
    assert amount_in_words(99, "hi") == "निन्यानवे रुपये मात्र"
    assert amount_in_words(35, "hi") == "पैंतीस रुपये मात्र"
    assert amount_in_words(150, "hi") == "एक सौ पचास रुपये मात्र"
    assert amount_in_words(12500000, "hi") == "एक करोड़ पच्चीस लाख रुपये मात्र"


def test_rejects_non_positive():
    with pytest.raises(ValueError):
        amount_in_words(0, "en")
