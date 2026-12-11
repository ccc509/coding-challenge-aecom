class DomainError(Exception):
    """Base for errors the API maps to HTTP status codes."""


class NotFound(DomainError):
    pass


class Conflict(DomainError):
    pass


class InvalidBuilding(DomainError):
    pass
