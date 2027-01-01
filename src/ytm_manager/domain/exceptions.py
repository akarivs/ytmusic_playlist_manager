"""Typed domain exception hierarchy."""


class YtmManagerError(Exception):
    """Base exception for all application errors."""


class AuthError(YtmManagerError):
    """Raised when YouTube Music credentials are missing, malformed, or expired."""


class SessionExpiredError(AuthError):
    """Raised when YouTube Music rejects an authenticated request due to expired cookies/session."""


class ProviderError(YtmManagerError):
    """Raised when the remote YouTube Music provider returns an error."""


class SyncError(YtmManagerError):
    """Raised when a synchronization step cannot complete."""


class StorageError(YtmManagerError):
    """Raised on local SQLite persistence errors."""
