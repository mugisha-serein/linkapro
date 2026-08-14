import pytest

from domain.vendors.shared.validation import (
    bounded_text,
    has_control_characters,
)


def test_bounded_text_accepts_multiline_whitespace():
    assert (
        bounded_text(
            "Line one\nLine two\r\nLine three\tends",
            field_name="description",
            max_length=5000,
        )
        == "Line one\nLine two\r\nLine three\tends"
    )


def test_bounded_text_strips_surrounding_whitespace_but_keeps_inner_newlines():
    assert (
        bounded_text(
            "  Line one\nLine two  ",
            field_name="description",
            max_length=5000,
        )
        == "Line one\nLine two"
    )


@pytest.mark.parametrize(
    "control",
    [
        "\x00",  # NUL
        "\x08",  # backspace
        "\x0b",  # vertical tab
        "\x0c",  # form feed
        "\x1b",  # ESC
        "\x1f",  # unit separator
        "\x7f",  # DEL
    ],
)
def test_bounded_text_rejects_unsafe_control_characters(control):
    with pytest.raises(ValueError) as exc_info:
        bounded_text(
            f"line one{control}line two",
            field_name="description",
            max_length=5000,
        )
    assert str(exc_info.value) == "Control characters are not allowed."


def test_has_control_characters_ignores_tab_lf_cr():
    assert has_control_characters("plain text") is False
    assert has_control_characters("line one\nline two") is False
    assert has_control_characters("line one\r\nline two") is False
    assert has_control_characters("line one\tline two") is False
    assert has_control_characters("line one\x00line two") is True
