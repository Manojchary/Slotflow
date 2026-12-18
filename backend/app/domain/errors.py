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


class RateLimitedError(DomainError):
    def __init__(self, retry_after_seconds: int) -> None:
        minutes = -(-retry_after_seconds // 60)
        wait = "1 minute" if minutes == 1 else f"{minutes} minutes"
        super().__init__("too_many_requests", f"Too many attempts. Please try again in {wait}.")
        self.retry_after_seconds = retry_after_seconds


class InvalidInputError(DomainError):
    """The request has the right shape but breaks a business rule."""
