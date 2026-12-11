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
exec /entrypoint.sh
