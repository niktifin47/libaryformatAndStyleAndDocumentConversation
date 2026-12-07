class DocumentParseError(ValueError):
    """Raised when an input document cannot be parsed."""


class ResourceLimitError(ValueError):
    """Raised when an input exceeds a built-in or caller-configured resource limit."""
