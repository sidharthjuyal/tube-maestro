"""Errors that are safe to show to the user. Messages must never contain credentials."""


class YtHandsError(Exception):
    """Base class for expected failures."""


class ConfigError(YtHandsError):
    """profiles.yaml is missing or invalid."""


class AuthError(YtHandsError):
    """Login, token storage or channel verification failed."""


class BlockedRequestError(YtHandsError):
    """An outgoing request is not on the allowlist."""
