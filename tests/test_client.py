"""Tests for RideWithGPSClient against a local fake Ride with GPS API.

Each test starts a small aiohttp web server that answers like the real API
(response shapes follow https://ridewithgps.com/api/v1/doc) and points the
client at it. All values are made up; nothing here talks to ridewithgps.com.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

import aioridewithgps.client as client_module
from aioridewithgps import (
    ApiError,
    AuthenticationError,
    ForbiddenError,
    NotFoundError,
    RideWithGPSClient,
)

API_KEY = "test-api-key"
TOKEN = "test-auth-token"

# Minimal user object in the current API shape: a single "name" field.
USER = {
    "id": 42,
    "name": "Test Rider",
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-02T00:00:00Z",
}


def trip(trip_id: int) -> dict[str, Any]:
    """A trip summary with the required fields plus a few optional ones."""
    return {
        "id": trip_id,
        "user_id": 42,
        "name": f"Ride {trip_id}",
        "distance": 12487.3,  # meters
        "duration": 3600,  # seconds
        "moving_time": 3300,  # seconds
        "elevation_gain": 120.5,  # meters
        "elevation_loss": 118.0,  # meters
        "created_at": "2026-05-01T12:00:00Z",
        "updated_at": "2026-05-01T13:00:00Z",
        "visibility": "followers_only",
        "activity_type": "cycling:generic",
        "avg_speed": 22.7,  # km/h
        "html_url": f"https://ridewithgps.com/trips/{trip_id}",
    }


def route(route_id: int) -> dict[str, Any]:
    """A route summary with the required fields."""
    return {
        "id": route_id,
        "user_id": 42,
        "name": f"Route {route_id}",
        "distance": 40000.0,
        "elevation_gain": 300.0,
        "elevation_loss": 300.0,
        "created_at": "2026-04-01T00:00:00Z",
        "updated_at": "2026-04-01T00:00:00Z",
        "visibility": "public",
    }


def page(key: str, items: list[dict[str, Any]], next_url: str | None) -> dict:
    """Wrap items in the documented list response with meta.pagination."""
    return {
        key: items,
        "meta": {
            "pagination": {
                "record_count": 3,
                "page_count": 2,
                "page_size": 200,
                "next_page_url": next_url,
            }
        },
    }


@pytest.fixture
async def fake_api(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Callable[[web.Application], Any]]:
    """Start a fake API from a web.Application and point the client at it.

    Usage inside a test:  session = await fake_api(app)
    Returns an aiohttp session; the server and session close after the test.
    """
    servers: list[TestServer] = []
    sessions: list[aiohttp.ClientSession] = []

    async def start(app: web.Application) -> aiohttp.ClientSession:
        server = TestServer(app)
        await server.start_server()
        servers.append(server)
        # The client builds every URL from this module-level constant.
        monkeypatch.setattr(
            client_module, "API_BASE_URL", str(server.make_url("/api/v1"))
        )
        session = aiohttp.ClientSession()
        sessions.append(session)
        return session

    yield start

    for session in sessions:
        await session.close()
    for server in servers:
        await server.close()


def authed(handler: Callable) -> Callable:
    """Wrap a handler so it returns 401 unless both auth headers are correct."""

    async def wrapper(request: web.Request) -> web.StreamResponse:
        if (
            request.headers.get("x-rwgps-api-key") != API_KEY
            or request.headers.get("x-rwgps-auth-token") != TOKEN
        ):
            return web.json_response({"errors": ["Unauthorized"]}, status=401)
        return await handler(request)

    return wrapper


async def test_authenticate_parses_token_and_user(fake_api) -> None:
    """Login returns the token; display_name falls back to the API's name."""
    seen: dict[str, Any] = {}

    async def login(request: web.Request) -> web.Response:
        seen["api_key"] = request.headers.get("x-rwgps-api-key")
        seen["body"] = await request.json()
        return web.json_response(
            {
                "auth_token": {
                    "auth_token": TOKEN,
                    "api_key": API_KEY,
                    "created_at": "2026-12-20T00:00:00Z",
                    "updated_at": "2026-12-20T00:00:00Z",
                    "user": {**USER, "email": "rider@example.com"},
                }
            },
            status=201,
        )

    app = web.Application()
    app.router.add_post("/api/v1/auth_tokens.json", login)
    session = await fake_api(app)

    auth = await RideWithGPSClient.authenticate(
        session, api_key=API_KEY, email="rider@example.com", password="pw"
    )

    assert seen["api_key"] == API_KEY
    assert seen["body"] == {"user": {"email": "rider@example.com", "password": "pw"}}
    assert auth.auth_token == TOKEN
    assert auth.user.id == 42
    assert auth.user.name == "Test Rider"
    assert auth.user.display_name == "Test Rider"
    assert auth.user.email == "rider@example.com"


async def test_authenticate_bad_credentials(fake_api) -> None:
    """A 401 from the login endpoint raises AuthenticationError."""

    async def login(request: web.Request) -> web.Response:
        return web.json_response({"errors": ["Invalid login"]}, status=401)

    app = web.Application()
    app.router.add_post("/api/v1/auth_tokens.json", login)
    session = await fake_api(app)

    with pytest.raises(AuthenticationError):
        await RideWithGPSClient.authenticate(
            session, api_key=API_KEY, email="x@example.com", password="bad"
        )


async def test_get_user_without_email(fake_api) -> None:
    """The current user endpoint may omit email; it becomes an empty string."""

    async def current(request: web.Request) -> web.Response:
        return web.json_response({"user": USER})

    app = web.Application()
    app.router.add_get("/api/v1/users/current.json", authed(current))
    session = await fake_api(app)

    user = await RideWithGPSClient(session, API_KEY, TOKEN).get_user()

    assert user.email == ""
    assert user.display_name == "Test Rider"
    assert user.first_name == ""


async def test_get_all_trips_follows_pagination(fake_api) -> None:
    """get_all_trips keeps requesting pages until next_page_url is null."""
    pages_requested: list[tuple[str, str]] = []

    async def trips(request: web.Request) -> web.Response:
        p = request.query["page"]
        pages_requested.append((p, request.query["page_size"]))
        if p == "1":
            return web.json_response(
                page("trips", [trip(1), trip(2)], "https://example/next")
            )
        return web.json_response(page("trips", [trip(3)], None))

    app = web.Application()
    app.router.add_get("/api/v1/trips.json", authed(trips))
    session = await fake_api(app)

    result = await RideWithGPSClient(session, API_KEY, TOKEN).get_all_trips()

    assert [t.id for t in result] == [1, 2, 3]
    assert pages_requested == [("1", "200"), ("2", "200")]
    assert result[0].visibility == "followers_only"
    assert result[0].activity_type == "cycling:generic"
    assert result[0].html_url == "https://ridewithgps.com/trips/1"


async def test_get_trip_and_track_points(fake_api) -> None:
    """Trip detail parses the summary; track points come back as [lat, lng]."""

    async def detail(request: web.Request) -> web.Response:
        body = trip(7)
        body["track_points"] = [
            {"x": -83.0, "y": 40.0, "d": 0.0},
            {"x": -83.1, "y": 40.1, "d": 15.2},
        ]
        return web.json_response({"trip": body})

    app = web.Application()
    app.router.add_get("/api/v1/trips/7.json", authed(detail))
    session = await fake_api(app)
    client = RideWithGPSClient(session, API_KEY, TOKEN)

    summary = await client.get_trip(7)
    points = await client.get_trip_track_points(7)

    assert summary.name == "Ride 7"
    assert summary.distance == 12487.3
    assert points == [[40.0, -83.0], [40.1, -83.1]]


async def test_get_all_routes_single_page(fake_api) -> None:
    """A single page with next_page_url null makes exactly one request."""
    calls = 0

    async def routes(request: web.Request) -> web.Response:
        nonlocal calls
        calls += 1
        return web.json_response(page("routes", [route(5)], None))

    app = web.Application()
    app.router.add_get("/api/v1/routes.json", authed(routes))
    session = await fake_api(app)

    result = await RideWithGPSClient(session, API_KEY, TOKEN).get_all_routes()

    assert calls == 1
    assert [r.id for r in result] == [5]


async def test_get_sync(fake_api) -> None:
    """Sync passes since/assets and returns items plus the next 'since' value."""
    seen: dict[str, str] = {}

    async def sync(request: web.Request) -> web.Response:
        seen.update(request.query)
        return web.json_response(
            {
                "items": [
                    {
                        "item_type": "trip",
                        "item_id": 9,
                        "item_user_id": 42,
                        "item_url": "https://ridewithgps.com/api/v1/trips/9.json",
                        "action": "created",
                        "datetime": "2026-12-19T10:00:00Z",
                        "collection": None,
                    }
                ],
                "meta": {
                    "rwgps_datetime": "2026-12-20T00:00:00Z",
                    "next_sync_url": "https://ridewithgps.com/api/v1/sync.json?since=x",
                },
            }
        )

    app = web.Application()
    app.router.add_get("/api/v1/sync.json", authed(sync))
    session = await fake_api(app)

    result = await RideWithGPSClient(session, API_KEY, TOKEN).get_sync(
        "1970-01-01", assets="trips"
    )

    assert seen == {"since": "1970-01-01", "assets": "trips"}
    assert result.items[0].item_id == 9
    assert result.items[0].action == "created"
    assert result.rwgps_datetime == "2026-12-20T00:00:00Z"


@pytest.mark.parametrize(
    ("status", "exc"),
    [(401, AuthenticationError), (403, ForbiddenError), (404, NotFoundError)],
)
async def test_status_codes_map_to_exceptions(fake_api, status: int, exc) -> None:
    """401, 403 and 404 raise their specific exception types."""

    async def fail(request: web.Request) -> web.Response:
        return web.json_response({"errors": ["nope"]}, status=status)

    app = web.Application()
    app.router.add_get("/api/v1/trips/1.json", fail)
    session = await fake_api(app)

    with pytest.raises(exc):
        await RideWithGPSClient(session, API_KEY, TOKEN).get_trip(1)


async def test_api_error_message_from_errors_list(fake_api) -> None:
    """Other errors raise ApiError with the API's error list and code."""

    async def fail(request: web.Request) -> web.Response:
        return web.json_response(
            {
                "errors": ["Upgrade required", "Second reason"],
                "error_code": "membership_required",
            },
            status=422,
        )

    app = web.Application()
    app.router.add_get("/api/v1/trips/1.json", fail)
    session = await fake_api(app)

    with pytest.raises(ApiError) as info:
        await RideWithGPSClient(session, API_KEY, TOKEN).get_trip(1)

    assert info.value.status == 422
    assert info.value.message == "Upgrade required; Second reason (membership_required)"


async def test_api_error_plain_text_body(fake_api) -> None:
    """A non-JSON error body is passed through unchanged."""

    async def fail(request: web.Request) -> web.Response:
        return web.Response(text="Bad gateway", status=502)

    app = web.Application()
    app.router.add_get("/api/v1/trips/1.json", fail)
    session = await fake_api(app)

    with pytest.raises(ApiError) as info:
        await RideWithGPSClient(session, API_KEY, TOKEN).get_trip(1)

    assert info.value.message == "Bad gateway"


async def test_non_object_json_raises_api_error(fake_api) -> None:
    """A JSON array (or other non-object) top level raises ApiError."""

    async def odd(request: web.Request) -> web.Response:
        return web.json_response([1, 2, 3])

    app = web.Application()
    app.router.add_get("/api/v1/trips/1.json", odd)
    session = await fake_api(app)

    with pytest.raises(ApiError):
        await RideWithGPSClient(session, API_KEY, TOKEN).get_trip(1)
