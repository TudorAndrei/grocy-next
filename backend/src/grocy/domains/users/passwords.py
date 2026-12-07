"""Password hashes compatible with PHP password_hash and password_verify.

PHP writes bcrypt as $2y$ and reads only the first 72 bytes of a password, up
to the first NUL byte. The Python bcrypt library writes $2b$ (the same
algorithm) and rejects longer input, so both rules are applied here.
"""

import bcrypt
from passlib.context import CryptContext

# password_needs_rehash() is false only for bcrypt with PHP 8.4's default cost 12.
CURRENT_PREFIX = "$2y$12$"
_BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2x$", "$2y$")
_LEGACY_HASHES = CryptContext(
    schemes=["argon2", "md5_crypt", "sha256_crypt", "sha512_crypt", "des_crypt", "bsdi_crypt"]
)
# Checked when no stored hash exists, so unknown users cost one bcrypt check too.
_DUMMY_HASH = bcrypt.hashpw(b"grocy-next", bcrypt.gensalt()).decode()


def _bytes(password: str) -> bytes:
    return password.encode("utf-8", "surrogateescape")


def hash_password(password: str) -> str:
    """password_hash(PASSWORD_DEFAULT); callers reject NUL bytes with their own message."""
    if "\x00" in password:
        raise ValueError("password contains a NUL byte")
    hashed = bcrypt.hashpw(_bytes(password)[:72], bcrypt.gensalt(rounds=12))
    return hashed.decode().replace("$2b$", "$2y$", 1)


def _verify(password: str, stored: str) -> bool:
    raw = _bytes(password)
    if stored.startswith(_BCRYPT_PREFIXES):
        try:
            return bcrypt.checkpw(raw.split(b"\x00", 1)[0][:72], stored.encode())
        except ValueError:
            return False
    kind = _LEGACY_HASHES.identify(stored)
    if kind is not None:
        try:
            return _LEGACY_HASHES.verify(
                raw if kind == "argon2" else raw.split(b"\x00", 1)[0], stored
            )
        except (ValueError, TypeError):
            return False
    return False


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        _verify(password, _DUMMY_HASH)
        return False
    return _verify(password, stored)


def needs_rehash(stored: str) -> bool:
    return not stored.startswith(CURRENT_PREFIX)
