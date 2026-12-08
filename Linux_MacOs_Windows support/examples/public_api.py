"""Convert Markdown to HTML with a preset and a caller-supplied input limit."""

from api_format_fix import (
    ResourceLimitError,
    ResourceLimits,
    format_content,
    get_format_capabilities,
)


def main() -> None:
    source = "# Project update\n\n**Ready to share.**"
    capabilities = get_format_capabilities()
    assert capabilities[".md"].can_read and capabilities[".html"].can_write

    html = format_content(
        source, "md", "html", preset="friendly", resource_limits=ResourceLimits(max_input_bytes=1024)
    )
    assert isinstance(html, str) and "<strong>Ready to share.</strong>" in html

    try:
        format_content(source, "md", "html", resource_limits=ResourceLimits(max_input_bytes=4))
    except ResourceLimitError:
        print("Rejected content that exceeded the input limit.")
    else:
        raise AssertionError("Expected the input limit to reject the conversion.")

    print(html)


if __name__ == "__main__":
    main()
