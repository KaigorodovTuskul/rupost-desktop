from rupost_core.models import Card
from rupost_desktop.toast import clamp, title_and_body


def card(
    uid: int = 1, sender: str = "Alice <alice@example.invalid>", subject: str = "Тема"
) -> Card:
    return Card(
        id=uid, epoch=1, uid=uid, sender=sender, subject=subject, date="", received=0.0, unread=True
    )


def test_sender_stays_visible_when_the_subject_is_hidden():
    one = [card()]
    assert title_and_body(one, hide_subject=True) == (
        "Новое письмо в RuPost",
        "Alice <alice@example.invalid>",
    )
    assert title_and_body(one, hide_subject=False) == ("Тема", "Alice <alice@example.invalid>")


def test_several_cards_collapse_into_one_summary():
    cards = [card(1), card(2, sender="Bob <bob@example.invalid>", subject="Вторая")]
    expected = ("Новых писем: 2", "Bob <bob@example.invalid>")
    assert title_and_body(cards, hide_subject=False) == expected
    assert title_and_body(cards, hide_subject=True) == expected


def test_long_fields_are_clamped_with_an_ellipsis():
    long = "я" * 500
    title, body = title_and_body([card(subject=long, sender=long)], hide_subject=False)
    assert len(title) <= 120 and title.endswith("…")
    assert len(body) <= 200 and body.endswith("…")


def test_whitespace_is_collapsed_and_missing_subject_has_a_placeholder():
    assert clamp("  a\n\n b  ", 100) == "a b"
    assert title_and_body([card(subject="   ")], hide_subject=False)[0] == "Без темы"
