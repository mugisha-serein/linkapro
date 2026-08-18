"""Vault-backed field encryption for identity at-rest secrets.

This package hosts the envelope-encryption stack (EncryptedField carrier,
AES-GCM field crypto, JSON payload helpers, the IKeyProvider port, and the
HashiCorp Vault Transit implementation) that the identity infrastructure uses
to encrypt OAuth tokens, TOTP secrets, and pending OAuth-link payloads at
rest.
"""
