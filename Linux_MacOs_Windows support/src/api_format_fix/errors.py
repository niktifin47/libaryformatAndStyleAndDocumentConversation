class ApiFormatFixError(Exception):
    """Base class for API Format Fix errors."""


class DocumentParseError(ApiFormatFixError, ValueError):
    """Raised when an input document cannot be parsed."""


class ResourceLimitError(ApiFormatFixError, ValueError):
    """Raised when an input exceeds a built-in or caller-configured resource limit."""


class UnsupportedFormatError(ApiFormatFixError, ValueError):
    """Raised when an input or output format is not supported."""


class MissingDependencyError(ApiFormatFixError, ImportError):
    """Raised when an optional dependency required by a format is unavailable."""

    def __init__(self, message: str, package_name: str | None = None) -> None:
        super().__init__(message)
        self.package_name = package_name


class InvalidOptionError(ApiFormatFixError, ValueError):
    """Raised when a formatting option has an invalid value."""
