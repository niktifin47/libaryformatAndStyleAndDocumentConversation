from pathlib import Path

from api_format_fix import format_content

FIXTURES = Path(__file__).resolve().parents[2] / "test-fixtures"


def test_html_output_matches_escaping_golden_snapshot():
    source = (FIXTURES / "html-escaping.md").read_text(encoding="utf-8").strip()
    expected = (FIXTURES / "html-escaping.golden.html").read_text(encoding="utf-8")

    assert format_content(source, ".md", ".html") == expected
