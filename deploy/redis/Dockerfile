FROM redis/redis-stack-server:7.4.0-v8@sha256:798ab84d9f266936b034ab11c4d04a2b8e4b441884c5aa7d17ac951eefdf742a
COPY --chmod=755 start.sh /opspulse-start.sh
EXPOSE 6379
HEALTHCHECK --interval=15s --timeout=3s --retries=4 \
  CMD ["sh", "-ec", "REDISCLI_AUTH=\"$REDIS_PASSWORD\" redis-cli -e FT._LIST >/dev/null"]
CMD ["/opspulse-start.sh"]
