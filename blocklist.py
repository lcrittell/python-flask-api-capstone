"""
blocklist.py

Redis-backed JWT revocation list. When a user logs out (or a refresh token is
rotated) the token's `jti` is stored with a TTL equal to the token's remaining
lifetime, so the list cleans itself up and survives API restarts.
"""
import time

from extensions import get_redis

PREFIX = "jwt:blocklist:"


def revoke_token(jwt_payload):
    ttl = max(int(jwt_payload.get("exp", time.time()) - time.time()), 1)
    get_redis().set(PREFIX + jwt_payload["jti"], "1", ex=ttl)


def is_token_revoked(jwt_payload):
    return get_redis().exists(PREFIX + jwt_payload["jti"]) == 1
