"""
Encryption for small secrets kept in the database, such as the mobile.de API password
(27 Nov 2026, full app check item B12).

Stored values look like "enc1:<Fernet token>". Keys:
- FIELD_ENCRYPTION_KEY from the env file (one Fernet key, or several separated by commas: the first one
  encrypts, all of them can decrypt, so a key can be replaced without losing data);
- plus a key made from SECRET_KEY, used until FIELD_ENCRYPTION_KEY is set. Values saved with it can still be
  read after FIELD_ENCRYPTION_KEY is added; they are encrypted with the new key on their next save.

Make a key with:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
If all keys are lost (or SECRET_KEY changes while FIELD_ENCRYPTION_KEY was never set), the stored password
cannot be read any more and has to be typed in again in the settings.
"""
import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings

PREFIX = 'enc1:'
logger = logging.getLogger(__name__)


def _box():
    keys = []
    configured = getattr(settings, 'FIELD_ENCRYPTION_KEY', '') or ''
    for key in (part.strip() for part in configured.split(',')):
        if key:
            keys.append(Fernet(key.encode()))
    derived = hashlib.sha256(('drivebase-field-encryption:' + settings.SECRET_KEY).encode()).digest()
    keys.append(Fernet(base64.urlsafe_b64encode(derived)))
    return MultiFernet(keys)


def is_encrypted(value):
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(value):
    """Plain text -> stored text. Empty values and values that are already encrypted stay as they are."""
    if not value or is_encrypted(value):
        return value
    return PREFIX + _box().encrypt(value.encode('utf-8')).decode('ascii')


def decrypt(value):
    """Stored text -> plain text. Old plain values (from before 27 Nov 2026) come back unchanged.

    If the value cannot be read with the current keys, None is returned (and logged), so mobile.de reports
    "not configured" instead of the app crashing.
    """
    if not is_encrypted(value):
        return value
    try:
        return _box().decrypt(value[len(PREFIX):].encode('ascii')).decode('utf-8')
    except (InvalidToken, ValueError):
        logger.error("A stored secret cannot be decrypted with the current keys; it has to be entered again.")
        return None
