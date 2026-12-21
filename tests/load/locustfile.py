"""Load test for the locations API: mostly reads, with rare updates, creates and deletes.

Run it against a server that is already running (see tests/load/README.md). Only the
database-backed routes are exercised. The departures, weather and briefing routes call
rate-limited upstream APIs, so they are left out on purpose.
"""

import os
import random
import time
import uuid
from http import HTTPStatus
from typing import Any

from locust import HttpUser, between, task
from locust.exception import StopUser

LOCATIONS = "/api/v1/locations"
# Status 0 means no response arrived (refused or dropped connection). Those seed attempts are retried.
SEED_ATTEMPTS = 3
SEED_RETRY_DELAY_S = 1.0
# A fixed alias, so repeated runs update one row instead of piling up rows.
BASE_LOCATION: dict[str, Any] = {
    "alias": "load-home",
    "lat": 60.2055,
    "lon": 24.6559,
    "stop_id": "HSL:2112401",
}


def _auth_headers() -> dict[str, str]:
    # Reads the same variables the server reads, so one .env file serves both.
    token = os.environ.get("AUTH_TOKEN") or os.environ.get("MCP_AUTH_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


class LocationUser(HttpUser):
    """One user of the locations API. Reads dominate; updates, creates and deletes are rarer."""

    host = "http://localhost:8000"
    wait_time = between(1, 3)

    def on_start(self) -> None:
        self.client.headers.update(_auth_headers())
        self.created: list[str] = []
        self.seeded = False
        for attempt in range(1, SEED_ATTEMPTS + 1):
            with self.client.post(
                LOCATIONS, json=BASE_LOCATION, name="POST seed", catch_response=True
            ) as resp:
                if resp.status_code == HTTPStatus.CREATED:
                    resp.success()
                    self.seeded = True
                    return
                resp.failure(f"seed attempt {attempt} returned {resp.status_code}")
            # Other statuses (401, 500, ...) are not transient, so only status 0 is retried.
            if resp.status_code != 0:
                break
            time.sleep(SEED_RETRY_DELAY_S)
        # Stopping the user here skips the tasks, so the run reports one clear cause.
        raise StopUser(
            f"seed failed after {attempt} attempt(s): is the API running at {self.host}?"
        )

    @task(20)
    def read_locations(self) -> None:
        with self.client.get(
            LOCATIONS, name="GET locations", catch_response=True
        ) as resp:
            if resp.status_code != HTTPStatus.OK:
                resp.failure(f"list returned {resp.status_code}")
            elif BASE_LOCATION["alias"] not in {loc["alias"] for loc in resp.json()}:
                resp.failure("seeded location missing from the list")
            else:
                resp.success()

    @task(2)
    def update_location(self) -> None:
        lat = round(random.uniform(60.15, 60.30), 4)
        body = {**BASE_LOCATION, "lat": lat}
        with self.client.post(
            LOCATIONS, json=body, name="POST update", catch_response=True
        ) as resp:
            if resp.status_code != HTTPStatus.CREATED:
                resp.failure(f"update returned {resp.status_code}")
            elif resp.json()["lat"] != lat:
                resp.failure("update did not store the new latitude")
            else:
                resp.success()

    @task
    def create_location(self) -> None:
        alias = f"load-{uuid.uuid4().hex[:12]}"
        body = {"alias": alias, "lat": 60.2, "lon": 24.8, "stop_id": "HSL:2112402"}
        with self.client.post(
            LOCATIONS, json=body, name="POST create", catch_response=True
        ) as resp:
            if resp.status_code != HTTPStatus.CREATED:
                resp.failure(f"create returned {resp.status_code}")
            else:
                self.created.append(alias)
                resp.success()

    @task
    def delete_location(self) -> None:
        if not self.created:
            return
        alias = self.created.pop()
        with self.client.delete(
            f"{LOCATIONS}/{alias}", name="DELETE alias", catch_response=True
        ) as resp:
            if resp.status_code != HTTPStatus.NO_CONTENT:
                resp.failure(f"delete returned {resp.status_code}")
            else:
                resp.success()

    def on_stop(self) -> None:
        # Remove what this run wrote, so the database is left as it was found.
        aliases = list(self.created)
        # A failed seed wrote nothing, so the fixed alias is only removed after a successful seed.
        if self.seeded:
            aliases.append(BASE_LOCATION["alias"])
        for alias in aliases:
            with self.client.delete(
                f"{LOCATIONS}/{alias}", name="cleanup", catch_response=True
            ) as resp:
                # 404 means the row is already gone, for example after another user removed it.
                if resp.status_code in (HTTPStatus.NO_CONTENT, HTTPStatus.NOT_FOUND):
                    resp.success()
                else:
                    resp.failure(f"cleanup of {alias!r} returned {resp.status_code}")
        self.created.clear()
