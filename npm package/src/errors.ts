/** Base class for library-defined conversion errors, not native I/O or type errors. */
export class ApiFormatFixError extends Error {
  constructor(message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = new.target.name;
  }
}

/** The document is malformed, encrypted, or otherwise cannot be read. */
export class DocumentParseError extends ApiFormatFixError {}

/** A built-in or caller-configured resource limit was exceeded. */
export class ResourceLimitError extends ApiFormatFixError {}

/** The requested input or output format is not supported. */
export class UnsupportedFormatError extends ApiFormatFixError {}

/** An option value (preset, color scheme, font, limit, ...) is not valid. */
export class InvalidOptionError extends ApiFormatFixError {}

/** An optional peer dependency required for a format is not installed. */
export class MissingDependencyError extends ApiFormatFixError {
  readonly packageName: string;

  constructor(message: string, packageName: string, options?: ErrorOptions) {
    super(message, options);
    this.packageName = packageName;
  }
}
