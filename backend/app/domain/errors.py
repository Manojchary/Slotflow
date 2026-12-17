"""Expected failures. The API layer maps each kind to an HTTP status."""


class DomainError(Exception):
    """`code` is a stable identifier for clients. `message` is safe to show to users."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AuthenticationError(DomainError):
    pass


class PermissionDeniedError(DomainError):
    pass


class NotFoundError(DomainError):
    pass


class ConflictError(DomainError):
    pass


class ServiceUnavailableError(DomainError):
    """Something this depends on is missing or down. Trying again later can help."""


class InvalidInputError(DomainError):
    """The request has the right shape but breaks a business rule."""
