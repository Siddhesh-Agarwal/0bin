import zerobin

MAX_CSS_LINE_COUNT = 100


def test_minified_css_bundle_is_actually_compressed() -> None:
    css = (zerobin.ROOT_DIR / "static/css/style.min.css").read_text(encoding="utf-8")

    assert css.strip()
    # Expanded dart-sass output is >10k lines; compressed output is only a
    # handful of lines once the concatenation comments are added.
    assert css.count("\n") < MAX_CSS_LINE_COUNT
