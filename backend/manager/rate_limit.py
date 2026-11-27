"""
Attempt limits for the login and account emails (27 Nov 2026, full app check item A3).

Counts attempts per key (an account name or an IP address) for a fixed time window. The counts live in
the "ratelimit" cache: one process in development and tests, a file cache in production (settings_prod)
so both Gunicorn workers share them. A server restart resets the counts, which is fine.
"""
import hashlib
import time

from django.conf import settings
from django.core.cache import caches

WINDOW_SECONDS = 15 * 60
TOO_MANY = "Too many attempts. Please wait 15 minutes and try again."

# How many in one window
LOGIN_FAILS_PER_ACCOUNT = 5     # wrong passwords for one account
LOGIN_FAILS_PER_IP = 20         # wrong passwords or unknown accounts from one address
LOGIN_EMAILS_PER_ACCOUNT = 5    # login emails sent for one account
RESET_EMAILS_PER_ACCOUNT = 3    # password reset emails for one account
RESET_REQUESTS_PER_IP = 10      # password reset requests from one address
REGISTRATIONS_PER_IP = 5        # new registrations from one address


def _cache():
    return caches['ratelimit' if 'ratelimit' in settings.CACHES else 'default']


def _key(scope, value):
    digest = hashlib.sha256(str(value).strip().lower().encode('utf-8')).hexdigest()[:32]
    return f"rl:{scope}:{digest}"


def is_blocked(scope, value, limit):
    """True when this key already used up its attempts in the current window."""
    if value in (None, ''):
        return False
    entry = _cache().get(_key(scope, value))
    return bool(entry) and entry[0] >= limit and entry[1] > time.time()


def count(scope, value, window=WINDOW_SECONDS):
    """Count one attempt. The window starts with the first attempt and does not move with later ones."""
    if value in (None, ''):
        return
    cache, key, now = _cache(), _key(scope, value), time.time()
    entry = cache.get(key)
    if not entry or entry[1] <= now:
        cache.set(key, (1, now + window), window)
    else:
        cache.set(key, (entry[0] + 1, entry[1]), max(1, int(entry[1] - now)))


def clear(scope, value):
    if value not in (None, ''):
        _cache().delete(_key(scope, value))
