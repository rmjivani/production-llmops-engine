#!/bin/sh
set -eu

case "${REDIS_PASSWORD:-}" in
    ""|*[!0-9A-Za-z_-]*)
        echo "Redis requires a URL-safe password" >&2
        exit 1
        ;;
esac
if [ "${#REDIS_PASSWORD}" -lt 32 ]; then
    echo "Redis password must be at least 32 characters" >&2
    exit 1
fi

umask 077
acl_file="$(mktemp /tmp/opspulse-redis.XXXXXX)"
digest="$(printf '%s' "$REDIS_PASSWORD" | sha256sum)"
digest="${digest%% *}"
printf 'user default on #%s ~opspulse:* +ping +client|setinfo +client|setname +select +ft._list +ft.create +ft.info +ft.search +hset +expire +multi +exec +eval +get +set +incr\n' "$digest" > "$acl_file"
export REDIS_ARGS="--bind 0.0.0.0 :: --protected-mode yes --aclfile $acl_file --appendonly yes --maxmemory 256mb --maxmemory-policy noeviction"

# Railway's command healthcheck requires a platform feature flag. Emit a
# readiness receipt without opening a new listener or logging the password.
(
    attempt=0
    while [ "$attempt" -lt 90 ]; do
        if REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli -e PING 2>/dev/null | grep -qx PONG &&
           REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli -e FT._LIST >/dev/null 2>&1; then
            echo "OpsPulse Redis ready: authenticated PING and FT._LIST succeeded"
            exit 0
        fi
        attempt=$((attempt + 1))
        sleep 1
    done
    echo "OpsPulse Redis readiness probe timed out" >&2
) &

exec /entrypoint.sh
