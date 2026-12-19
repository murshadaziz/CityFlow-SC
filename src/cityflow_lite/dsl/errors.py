"""Syntax error DTO and collecting ANTLR error listener for the DSL."""

from dataclasses import dataclass

from antlr4.error.ErrorListener import ErrorListener


def _is_int(value: object) -> bool:
    """Return whether value is an int and not a bool.

    Args: value: Value to inspect.
    Returns: True only for non-bool int values.
    Raises: None.
    Requires (pre): None.
    Ensures (post): Booleans return False.
    """
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class SyntaxIssue:
    """Immutable record describing one lexer or parser syntax error.

    AF: Represents a diagnostic emitted at 1-based line and 0-based column.
    RI: line >= 1; column >= 0; message is a str.
    Args: line: One-based source line number.
    column: Zero-based source column offset.
    message: Error message reported by ANTLR.
    Returns: A frozen SyntaxIssue instance.
    Raises: ValueError if line, column, or message has an invalid value.
    Requires (pre): line >= 1 and column >= 0.
    Ensures (post): The issue is immutable and satisfies its RI.
    """

    line: int
    column: int
    message: str

    def __post_init__(self) -> None:
        """Validate line, column, and message fields.

        Args: None.
        Returns: None.
        Raises: ValueError if line < 1, column < 0, or message is not a str.
        Requires (pre): line, column, and message are supplied.
        Ensures (post): self._check_rep() holds.
        """
        if not _is_int(self.line) or self.line < 1:
            raise ValueError("SyntaxIssue.line must be an integer >= 1")
        if not _is_int(self.column) or self.column < 0:
            raise ValueError("SyntaxIssue.column must be an integer >= 0")
        if not isinstance(self.message, str):
            raise ValueError("SyntaxIssue.message must be a string")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether all fields satisfy the SyntaxIssue RI."""
        return (
            _is_int(self.line)
            and self.line >= 1
            and _is_int(self.column)
            and self.column >= 0
            and isinstance(self.message, str)
        )


class CollectingErrorListener(ErrorListener):
    """ANTLR ErrorListener that collects SyntaxIssue objects silently.

    AF: Represents an ordered sequence of syntax diagnostics gathered while
        lexing and parsing one policy string.
    RI: self._issues is a list containing only SyntaxIssue instances.
    """

    def __init__(self) -> None:
        """Initialize an empty collecting error listener.

        Args: None.
        Returns: None.
        Raises: None.
        Requires (pre): None.
        Ensures (post): self.issues starts empty and self._check_rep() holds.
        """
        super().__init__()
        self._issues: list[SyntaxIssue] = []
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether _issues is a list of SyntaxIssue instances."""
        return isinstance(self._issues, list) and all(
            isinstance(item, SyntaxIssue) for item in self._issues
        )

    @property
    def issues(self) -> tuple[SyntaxIssue, ...]:
        """Return collected syntax issues as an immutable tuple.

        Args: None.
        Returns: Immutable snapshot of all collected SyntaxIssue records.
        Raises: AssertionError if the representation invariant fails.
        Requires (pre): self._check_rep() holds.
        Ensures (post): Mutating the returned object is impossible.
        """
        assert self._check_rep()
        result = tuple(self._issues)
        assert self._check_rep()
        return result

    def syntaxError(  # noqa: N802
        self,
        recognizer: object,
        offendingSymbol: object,  # noqa: N803
        line: int,
        column: int,
        msg: str,
        e: object,
    ) -> None:
        """Record one ANTLR syntax error without printing to the console.

        Args: recognizer: Lexer or parser reporting the error.
        offendingSymbol: Offending token or character (may be None).
        line: One-based line number of the error.
        column: Zero-based column offset of the error.
        msg: Diagnostic message string.
        e: RecognitionException instance or None.
        Returns: None.
        Raises: ValueError if line, column, or msg is invalid.
        Requires (pre): line >= 1, column >= 0, and msg is a str.
        Ensures (post): One SyntaxIssue is appended and self._check_rep() holds.
        """
        assert self._check_rep()
        self._issues.append(SyntaxIssue(line=line, column=column, message=msg))
        assert self._check_rep()


def attach_error_listener(lexer: object, parser: object) -> CollectingErrorListener:
    """Replace default console listeners on lexer and parser with a collector.

    Args: lexer: ANTLR lexer instance with removeErrorListeners/addErrorListener.
    parser: ANTLR parser instance with removeErrorListeners/addErrorListener.
    Returns: The shared CollectingErrorListener attached to both components.
    Raises: AssertionError if lexer or parser is None.
    Requires (pre): lexer and parser expose ANTLR error listener registration methods.
    Ensures (post): Default console error listeners are removed from both objects.
    """
    assert lexer is not None and parser is not None
    listener = CollectingErrorListener()
    lexer.removeErrorListeners()
    lexer.addErrorListener(listener)
    parser.removeErrorListeners()
    parser.addErrorListener(listener)
    return listener
