# aioridewithgps

[![PyPI](https://img.shields.io/pypi/v/aioridewithgps.svg)](https://pypi.org/project/aioridewithgps/)
[![Python versions](https://img.shields.io/pypi/pyversions/aioridewithgps.svg)](https://pypi.org/project/aioridewithgps/)
[![CI](https://github.com/scriptsandthings/aioridewithgps/actions/workflows/ci.yaml/badge.svg)](https://github.com/scriptsandthings/aioridewithgps/actions/workflows/ci.yaml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Async Python client for the [Ride with GPS](https://ridewithgps.com) API v1,
built on [aiohttp](https://docs.aiohttp.org/).

It was written as the backend for a Home Assistant integration, so it follows
Home Assistant's library rules: fully async, no I/O at import time, and the
caller owns the `aiohttp.ClientSession`.

## Features

- Email and password login that returns an auth token. The password is used
  once and never stored.
- Your profile, trips (rides) and routes, one page at a time or all pages.
- Trip detail, including the GPS track points.
- The sync endpoint, for cheap incremental updates.
- Typed dataclasses for every response, shipped with `py.typed`.
- One exception per failure: bad credentials, no access, not found, other API
  errors.

## Installation

```bash
pip install aioridewithgps
```

Python 3.12 or newer is required.

## Getting an API key

1. Log in at [ridewithgps.com](https://ridewithgps.com).
2. Open the [API clients page](https://ridewithgps.com/api/api_clients).
3. Create a new API client and copy its **API key**.

Keep the key out of your code. Put it in an environment variable or a secrets
manager, and delete the API client on Ride with GPS when you no longer need it.

## Quick start

```python
import asyncio
import os

import aiohttp

from aioridewithgps import RideWithGPSClient


async def main() -> None:
    api_key = os.environ["RWGPS_API_KEY"]

    async with aiohttp.ClientSession() as session:
        # Trade email and password for an auth token. Store only the token.
        auth = await RideWithGPSClient.authenticate(
            session,
            api_key=api_key,
            email=os.environ["RWGPS_EMAIL"],
            password=os.environ["RWGPS_PASSWORD"],
        )

        client = RideWithGPSClient(session, api_key=api_key, auth_token=auth.auth_token)

        user = await client.get_user()
        print(f"Hello, {user.name}!")

        for trip in (await client.get_all_trips())[:5]:
            print(f"{trip.name}: {trip.distance / 1000:.1f} km")


asyncio.run(main())
```

## Methods

| Method | Returns |
|---|---|
| `RideWithGPSClient.authenticate(session, api_key, email, password)` | `AuthToken` |
| `client.get_user()` | `User` |
| `client.get_trips(page=1, page_size=200)` | `PaginatedResult[TripSummary]` |
| `client.get_all_trips()` | `list[TripSummary]` |
| `client.get_trip(trip_id)` | `TripSummary` |
| `client.get_trip_track_points(trip_id)` | `list[list[float]]`, each `[lat, lng]` |
| `client.get_routes(page=1, page_size=200)` | `PaginatedResult[RouteSummary]` |
| `client.get_all_routes()` | `list[RouteSummary]` |
| `client.get_sync(since, assets="routes,trips")` | `SyncResult` |

`page_size` must be between 20 and 200. The `get_all_*` methods use 200 to
make as few requests as possible.

### Incremental updates with sync

```python
result = await client.get_sync(since="2026-01-01T00:00:00Z")
for item in result.items:
    print(item.item_type, item.item_id, item.action)

# Save this and pass it as `since` next time.
next_since = result.rwgps_datetime
```

## Data

Units follow the API: meters, seconds and km/h.

| `TripSummary` field | Unit | Example |
|---|---|---|
| `name` | | `"Morning Ride"` |
| `distance` | meters | `32186.9` |
| `duration` / `moving_time` | seconds | `5400` / `4800` |
| `elevation_gain` / `elevation_loss` | meters | `305` / `298` |
| `avg_speed` / `max_speed` | km/h | `24.1` / `52.3` |
| `avg_hr` / `max_hr` | bpm | `145` / `172` |
| `avg_watts` / `max_watts` | watts | `180` / `320` |
| `calories` | kcal | `850` |
| `departed_at` | ISO 8601 | `"2026-06-15T08:00:00-04:00"` |
| `activity_type` | `category:subcategory` | `"cycling:generic"` |
| `visibility` | | `"public"`, `"followers_only"`, `"mutual_followers_only"`, `"private"` |

Heart rate, power and cadence are `None` when the ride had no such sensor.

### User names

The current API returns a single `name`. `User.display_name` falls back to it,
so code written against older versions of this library keeps working.
`User.email` can be empty, because not every endpoint returns it.

## Errors

Every exception subclasses `RideWithGPSError`.

| Exception | When |
|---|---|
| `AuthenticationError` | 401: bad credentials, or the token was revoked |
| `ForbiddenError` | 403: the account can't access this resource |
| `NotFoundError` | 404: the trip, route or user doesn't exist |
| `ApiError` | Any other error status, or a response that isn't a JSON object |

`ApiError` has a `status` and a readable message built from the API's `errors`
list and `error_code`, for example `Upgrade required (membership_required)`.

```python
from aioridewithgps import AuthenticationError, RideWithGPSError

try:
    trips = await client.get_all_trips()
except AuthenticationError:
    ...  # ask the user to log in again
except RideWithGPSError as err:
    ...  # log and retry later
```

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[test]" ruff mypy
pytest
ruff check . && ruff format --check .
mypy
```

The tests run against a local fake API server. They need no network access and
no account.

## Links

- [Ride with GPS API documentation](https://ridewithgps.com/api/v1/doc)
- [Changelog](CHANGELOG.md)
- [Issues](https://github.com/scriptsandthings/aioridewithgps/issues)

## Disclaimer

This is an unofficial library. It is not affiliated with or endorsed by
Ride with GPS.

## License

[MIT](LICENSE)
