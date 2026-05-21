from ost.parsers.registry import detect_bank


def test_detect_hdfc_bank():
    text = "HDFC BANK STATEMENT\nA/c No: 50100123456789"
    bank, last4 = detect_bank(text)
    assert bank == "HDFC_BANK"
    assert last4 == "6789"


def test_detect_hdfc_card():
    text = "HDFC Bank Credit Card Statement\nCard ending 5678"
    bank, last4 = detect_bank(text)
    assert bank == "HDFC_CARD"
    assert last4 == "5678"


def test_detect_axis_card_masked():
    text = "Axis Bank Credit Card Statement\nCard No.: XXXX XXXX XXXX 4321"
    bank, last4 = detect_bank(text)
    assert bank == "AXIS_CARD"
    assert last4 == "4321"


def test_detect_icici_bank():
    text = "ICICI Bank Limited Account Statement\nAccount Number: 001234567890"
    bank, last4 = detect_bank(text)
    assert bank == "ICICI_BANK"
    assert last4 == "7890"


def test_detect_sbi_bank():
    text = "State Bank of India\nA/c No 30001112223"
    bank, last4 = detect_bank(text)
    assert bank == "SBI_BANK"
    assert last4 == "2223"


def test_detect_kotak_bank():
    text = "Kotak Mahindra Bank Statement\nAccount: 1234567890"
    bank, last4 = detect_bank(text)
    assert bank == "KOTAK_BANK"
    assert last4 == "7890"


def test_detect_unknown_returns_generic():
    text = "Mystery Co.\nAccount 1234567890"
    bank, last4 = detect_bank(text)
    assert bank == "GENERIC"
    assert last4 == "7890"
