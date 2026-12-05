"""Errors shared by the library and command-line interface."""


class QanError(Exception):
    """An actionable network, data or scan configuration error."""


class RetryLaterError(QanError):
    """The service requires collection to stop until a later attempt."""
