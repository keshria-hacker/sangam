"""
security.py — Field-level encryption for sensitive data at rest.
Uses Fernet (AES-128-CBC with HMAC-SHA256) with a master key from settings.
"""
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from .config import settings


class EncryptionError(Exception):
    """Raised when encryption/decryption fails."""
    pass


@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    master_key = settings.MASTER_KEY
    if not master_key:
        # P51B2-B: plain words — the desktop/start launchers create
        # this key themselves; a customer should never be handed a
        # Python command. Fail closed, say what is missing.
        raise EncryptionError(
            "Sangam's secret-keeping key is not set up yet, so "
            "this cannot be saved safely. Restart Sangam from its "
            "normal launcher (it creates the key on first start), "
            "then try again. Nothing was saved."
        )
    try:
        return Fernet(master_key.encode())
    except Exception as e:
        # FIX3 seam: no "MASTER_KEY: <word>" shape — the secret scrub
        # redacts the word after a labelled colon, which ate "Fernet"
        # and split detail from error.message.
        raise EncryptionError(
            "Sangam's secret-keeping key is damaged, so secrets "
            "cannot be saved or read safely. Nothing was saved. "
            "Restore the original key from your Sangam backup, "
            "then restart Sangam.") from e


def encrypt_field(plaintext: str) -> bytes:
    """Encrypt a string for database storage. Returns bytes."""
    if not plaintext:
        return b""
    return _get_fernet().encrypt(plaintext.encode())


def decrypt_field(ciphertext: bytes) -> str:
    """Decrypt bytes from database. Returns plaintext string."""
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext).decode()
    except InvalidToken:
        raise EncryptionError("Decryption failed — key mismatch or corrupted data") from None
    except Exception as e:
        raise EncryptionError(f"Decryption error: {e}") from e

# FIX5-SEC: secrets that used to sit in plaintext columns.
#
# Schema decision (docs/planning/fix5/SECURITY.md): keep the existing
# column names, widen them, and prefix the stored form so a legacy
# plaintext row is unambiguous — the FIX4 webhook_token precedent
# (same column, hash at rest) without a rename that would break
# backup/restore and the startup ALTER path. ``webhook_secret`` is an
# HMAC key: the server must recover it to verify a signature, so it
# is Fernet-encrypted (``enc:v1:<ciphertext>``, String(255)), never
# hashed. ``share_token`` is a bearer credential the server only
# compares, so it is SHA-256 hashed (``sha256:<hex>``, String(80))
# and shown once, like every other share/PAT token.
WEBHOOK_SECRET_PREFIX = "enc:v1:"
SHARE_TOKEN_HASH_PREFIX = "sha256:"


def encrypt_webhook_secret(raw: str) -> str:
    """Stored form of a workflow webhook HMAC secret.

    Raises EncryptionError when MASTER_KEY is missing/invalid: the
    create path shows the raw secret once, so it must fail closed
    (named 503) rather than store it in plaintext.
    """
    return WEBHOOK_SECRET_PREFIX + encrypt_field(raw).decode("ascii")


def try_encrypt_webhook_secret(raw: str) -> str | None:
    """Encrypted form, or None when encryption is unavailable.

    Only for mint paths that never show the secret (template /
    bundle / tool drafts): no usable credential was ever handed
    out, so storing none loses nothing and never stores plaintext.
    """
    try:
        return encrypt_webhook_secret(raw)
    except EncryptionError:
        return None


def decrypt_webhook_secret(stored: str | None) -> str | None:
    """Raw HMAC secret for a stored value, or None when unset.

    A value without the ``enc:v1:`` prefix is a legacy plaintext
    row (pre-FIX5) and is returned as-is so existing signed
    webhooks keep working; callers upgrade it on first use and the
    startup sweep encrypts it eagerly. An encrypted value that
    cannot be decrypted raises EncryptionError — the webhook
    handler treats that as "not authenticated", never a 500.
    """
    if not stored:
        return None
    if stored.startswith(WEBHOOK_SECRET_PREFIX):
        return decrypt_field(
            stored[len(WEBHOOK_SECRET_PREFIX):].encode("ascii"))
    return stored


def is_encrypted_webhook_secret(stored: str | None) -> bool:
    return bool(stored) and stored.startswith(WEBHOOK_SECRET_PREFIX)


def hash_share_token(raw: str) -> str:
    """Stored form of an agent share-link token (shown once)."""
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return SHARE_TOKEN_HASH_PREFIX + digest


def is_hashed_share_token(stored: str | None) -> bool:
    return bool(stored) and stored.startswith(SHARE_TOKEN_HASH_PREFIX)
