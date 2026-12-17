"""Venue and resource management, ownership, and what customers can browse."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.domain.users import Role
from tests.integration.conftest import LogIn

pytestmark = pytest.mark.integration

VENUE = {"name": "City Courts", "address": "12 MG Road, Bengaluru", "timezone": "Asia/Kolkata"}
RESOURCE = {"name": "Court 1", "duration_minutes": 60, "capacity": 4, "price_paise": 50_000}


def create_venue(client: TestClient, **changes: Any) -> Any:
    response = client.post("/api/v1/owner/venues", json=VENUE | changes)
    assert response.status_code == 201, response.text
    return response.json()


def create_resource(client: TestClient, venue_id: str, **changes: Any) -> Any:
    response = client.post(f"/api/v1/venues/{venue_id}/resources", json=RESOURCE | changes)
    assert response.status_code == 201, response.text
    return response.json()


def error_code(response: Any) -> Any:
    return response.json()["error"]["code"]


def test_owner_sets_up_a_venue_that_customers_can_browse(client: TestClient, log_in: LogIn) -> None:
    log_in("owner", Role.OWNER)
    venue = create_venue(client)
    resource = create_resource(client, venue["id"])
    assert venue["status"] == resource["status"] == "active"
    assert resource["opening_hours"] == []

    client.cookies.clear()
    listed = client.get("/api/v1/venues").json()
    assert listed == {"items": [{"id": venue["id"], **VENUE}], "total": 1}

    detail = client.get(f"/api/v1/venues/{venue['id']}").json()
    assert detail["resources"] == [{"id": resource["id"], **RESOURCE}]
    page = client.get(f"/api/v1/resources/{resource['id']}").json()
    assert page["venue"]["timezone"] == "Asia/Kolkata"
    assert "status" not in page


def test_owner_updates_a_venue_and_resource(client: TestClient, log_in: LogIn) -> None:
    log_in("owner", Role.OWNER)
    venue = create_venue(client)
    resource = create_resource(client, venue["id"])

    renamed = client.put(
        f"/api/v1/owner/venues/{venue['id']}",
        json={"name": " New name ", "address": "New address", "status": "active"},
    )
    assert (renamed.status_code, renamed.json()["name"]) == (200, "New name")
    changed = client.put(
        f"/api/v1/owner/resources/{resource['id']}",
        json=RESOURCE | {"price_paise": 75_000, "status": "active"},
    )
    assert (changed.status_code, changed.json()["price_paise"]) == (200, 75_000)
    detail = client.get(f"/api/v1/owner/venues/{venue['id']}").json()
    assert detail["venue"]["name"] == "New name"
    assert detail["resources"][0]["price_paise"] == 75_000


def test_venue_list_is_paginated_in_name_order(client: TestClient, log_in: LogIn) -> None:
    log_in("owner", Role.OWNER)
    for name in ("Cedar", "Aspen", "Birch"):
        create_venue(client, name=name)
    first = client.get("/api/v1/venues?limit=2").json()
    second = client.get("/api/v1/venues?limit=2&offset=2").json()
    assert [venue["name"] for venue in first["items"]] == ["Aspen", "Birch"]
    assert [venue["name"] for venue in second["items"]] == ["Cedar"]
    assert first["total"] == second["total"] == 3
    assert client.get("/api/v1/venues?limit=101").status_code == 422
    assert client.get("/api/v1/venues?limit=ten").status_code == 400


def test_inactive_venues_and_resources_are_hidden_from_customers_only(
    client: TestClient, log_in: LogIn
) -> None:
    log_in("owner", Role.OWNER)
    venue = create_venue(client)
    shown, hidden = (create_resource(client, venue["id"], name=name) for name in ("A", "B"))
    client.put(f"/api/v1/owner/resources/{hidden['id']}", json=RESOURCE | {"status": "inactive"})

    resources = client.get(f"/api/v1/venues/{venue['id']}").json()["resources"]
    assert [resource["id"] for resource in resources] == [shown["id"]]
    assert client.get(f"/api/v1/resources/{hidden['id']}").status_code == 404
    assert client.get(f"/api/v1/resources/{hidden['id']}/availability").status_code == 404
    assert client.get(f"/api/v1/owner/resources/{hidden['id']}").status_code == 200

    client.put(
        f"/api/v1/owner/venues/{venue['id']}",
        json={"name": "Closed", "address": "Closed", "status": "inactive"},
    )
    assert client.get("/api/v1/venues").json()["total"] == 0
    assert client.get(f"/api/v1/venues/{venue['id']}").status_code == 404
    assert client.get(f"/api/v1/resources/{shown['id']}").status_code == 404
    assert client.get(f"/api/v1/resources/{shown['id']}/availability").status_code == 404
    assert client.get("/api/v1/owner/venues").json()["total"] == 1


def test_only_the_owner_and_admins_can_manage_a_venue(client: TestClient, log_in: LogIn) -> None:
    log_in("owner", Role.OWNER)
    venue = create_venue(client)
    resource = create_resource(client, venue["id"])
    venue_path = f"/api/v1/owner/venues/{venue['id']}"
    resource_path = f"/api/v1/owner/resources/{resource['id']}"
    attempts: list[tuple[str, str, Any]] = [
        ("GET", venue_path, None),
        ("PUT", venue_path, {"name": "x", "address": "x", "status": "active"}),
        ("POST", f"/api/v1/venues/{venue['id']}/resources", RESOURCE),
        ("GET", resource_path, None),
        ("PUT", resource_path, RESOURCE | {"status": "active"}),
        ("PUT", f"{resource_path}/opening-hours", {"periods": []}),
    ]

    def statuses() -> set[int]:
        return {
            client.request(method, path, json=body).status_code for method, path, body in attempts
        }

    log_in("other-owner", Role.OWNER)
    assert statuses() == {403}
    assert client.get("/api/v1/owner/venues").json() == {"items": [], "total": 0}
    log_in("customer", Role.CUSTOMER)
    assert statuses() == {403}
    client.cookies.clear()
    assert statuses() == {401}

    log_in("owner", Role.OWNER)
    unchanged = client.get(venue_path).json()
    assert unchanged["venue"]["name"] == VENUE["name"]
    assert len(unchanged["resources"]) == 1
    log_in("admin", Role.ADMIN)
    assert statuses() == {200, 201}


def test_customers_cannot_create_or_list_managed_venues(client: TestClient, log_in: LogIn) -> None:
    log_in("customer", Role.CUSTOMER)
    assert client.post("/api/v1/owner/venues", json=VENUE).status_code == 403
    assert client.get("/api/v1/owner/venues").status_code == 403


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"timezone": "Mars/Base"}, 422),
        ({"timezone": "../etc/passwd"}, 422),
        ({"name": "   "}, 422),
        ({"name": "bad\x00name"}, 422),
        ({"owner_id": str(uuid4())}, 400),
    ],
)
def test_invalid_venues_are_rejected(
    client: TestClient, log_in: LogIn, changes: dict[str, Any], status: int
) -> None:
    log_in("owner", Role.OWNER)
    assert client.post("/api/v1/owner/venues", json=VENUE | changes).status_code == status


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"duration_minutes": 0}, 422),
        ({"duration_minutes": 61}, 422),
        ({"capacity": 0}, 422),
        ({"price_paise": 0}, 422),
        ({"price_paise": 499.5}, 422),
        ({"price_paise": "free"}, 400),
    ],
)
def test_invalid_resources_are_rejected(
    client: TestClient, log_in: LogIn, changes: dict[str, Any], status: int
) -> None:
    log_in("owner", Role.OWNER)
    venue = create_venue(client)
    path = f"/api/v1/venues/{venue['id']}/resources"
    assert client.post(path, json=RESOURCE | changes).status_code == status


def test_unknown_ids_are_not_found(client: TestClient, log_in: LogIn) -> None:
    log_in("owner", Role.OWNER)
    for path in (
        f"/api/v1/venues/{uuid4()}",
        f"/api/v1/resources/{uuid4()}",
        f"/api/v1/resources/{uuid4()}/availability",
        f"/api/v1/owner/venues/{uuid4()}",
        f"/api/v1/owner/resources/{uuid4()}",
    ):
        assert client.get(path).status_code == 404, path
    assert client.get("/api/v1/venues/not-an-id").status_code == 400


def test_timezone_list_offers_names_the_api_accepts(client: TestClient) -> None:
    names = client.get("/api/v1/timezones").json()
    assert {"Asia/Kolkata", "America/New_York", "UTC"} <= set(names)
