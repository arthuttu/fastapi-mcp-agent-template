import inspect
from collections.abc import Callable, Coroutine
from functools import wraps
from typing import Any

from cachetools import TTLCache

from commute.domain.models import Weather

TTL = 900  # seconds (15 minutes)
MAX_SIZE = 128  # at most one entry per rounded latitude/longitude pair

_cache: TTLCache[str, Weather] = TTLCache(maxsize=MAX_SIZE, ttl=TTL)


def weather_cache[**P](
    func: Callable[P, Coroutine[Any, Any, Weather]],
) -> Callable[P, Coroutine[Any, Any, Weather]]:
    """A simple in-memory cache for fetch_weather, backed by cachetools.TTLCache.

    Entries expire after TTL seconds, and the oldest entry is evicted once MAX_SIZE is reached.
    The cache is only read and written without awaiting in between, so it is safe on a single
    asyncio event loop. Concurrent misses for the same key can each call the upstream API.
    This is accepted for this demo; it is single-process and not meant for production.
    """

    signature = inspect.signature(func)

    def create_key(args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
        """Create a hashable key from the latitude and longitude (rounded).

        Arguments are bound by name, so positional and keyword calls share one entry.
        The client argument is ignored.
        """
        bound = signature.bind(*args, **kwargs)
        return f"{round(bound.arguments['lat'], 2)}_{round(bound.arguments['lon'], 2)}"

    @wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> Weather:
        key = create_key(args, kwargs)
        weather = _cache.get(key)
        if weather is not None:
            return weather
        result = await func(*args, **kwargs)
        _cache[key] = result
        return result

    return wrapper
