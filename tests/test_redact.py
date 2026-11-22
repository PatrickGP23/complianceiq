from app.redact import Redactor


def test_redacts_email_phone_abn():
    r = Redactor()
    text = "Contact jane.citizen@example.com on 0412 345 678 about ABN 51 824 753 556."
    out = r.redact(text)
    assert "jane.citizen@example.com" not in out.text
    assert "0412 345 678" not in out.text
    assert "51 824 753 556" not in out.text
    assert {"EMAIL_ADDRESS", "PHONE_NUMBER"} <= set(out.entities)


def test_redacted_text_scans_clean():
    r = Redactor()
    out = r.redact("Email bob@example.org or call 02 9876 5432.")
    assert r.scan(out.text) == []


def test_plain_text_unchanged():
    r = Redactor()
    text = "Casual employees usually receive a casual loading."
    assert r.redact(text).text == text
