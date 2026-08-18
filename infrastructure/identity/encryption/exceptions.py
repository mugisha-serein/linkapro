class EncryptionError(Exception):
    """Base exception for encryption stack errors."""


class InfrastructureUnavailableError(EncryptionError):
    """Raised when a critical infrastructure service is unavailable."""


class KeyProviderError(EncryptionError):
    """Raised when key wrapping/unwrapping fails."""
