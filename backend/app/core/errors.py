"""Domain exceptions. Services raise these; the API layer maps them to HTTP responses."""


class DomainError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFound(DomainError):
    status_code = 404
    code = "not_found"


class Conflict(DomainError):
    status_code = 409
    code = "conflict"


class ValidationFailed(DomainError):
    status_code = 422
    code = "validation_failed"


class AuthenticationFailed(DomainError):
    status_code = 401
    code = "authentication_failed"


class PermissionDenied(DomainError):
    status_code = 403
    code = "permission_denied"


class ServiceUnavailable(DomainError):
    """An optional dependency (e.g. AI) is switched off or unreachable. Core features are unaffected."""

    status_code = 503
    code = "service_unavailable"


class Gone(DomainError):
    """The thing existed but was deliberately removed (for example a file past its retention period)."""

    status_code = 410
    code = "gone"
