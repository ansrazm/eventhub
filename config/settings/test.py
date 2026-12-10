import os

# Always override: a short SECRET_KEY inherited from .env makes PyJWT warn (HS256 wants >= 32 bytes).
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production-use-0123456789abcdef"

from .base import *  # noqa: E402,F401,F403

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # faster tests

# Effectively disable throttling for the suite; tests/test_throttling.py lowers a rate explicitly.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_THROTTLE_RATES": {"anon": "100000/min", "user": "100000/min", "auth": "100000/min"},
}

# Never call the real provider from tests; AI tests switch it on with the `settings` fixture.
OPENROUTER_API_KEY = ""
