from redis.asyncio import Redis

# One atomic mutation, with expiration set only at the start of a window.
_TAKE_SLOT = """
local count = tonumber(redis.call('GET', KEYS[1]) or '0')
if count >= tonumber(ARGV[1]) then return 0 end
if count == 0 then
    redis.call('SET', KEYS[1], 1, 'EX', ARGV[2])
else
    redis.call('INCR', KEYS[1])
end
return 1
"""


class Budget:
    def __init__(self, redis: Redis, namespace: str):
        self.redis = redis
        self.prefix = f"opspulse:{namespace}:budget:"

    async def allow(self, name: str, maximum: int, window_seconds: int) -> bool:
        return bool(await self.redis.eval(
            _TAKE_SLOT, 1, self.prefix + name, maximum, window_seconds
        ))
