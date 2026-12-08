"""Helpers for API tests that need jobs: fake boards wired into the app."""

from collections.abc import Callable
from concurrent.futures import Executor, Future
from typing import Any, TypeVar

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.boards import FakeBoards

T = TypeVar("T")


class InlineExecutor(Executor):
    """Runs submitted work immediately (deterministic background syncs)."""

    def submit(self, fn: Callable[..., T], /, *args: Any, **kwargs: Any) -> Future[T]:
        future: Future[T] = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except BaseException as exc:
            future.set_exception(exc)
        return future


def use_fake_boards(app: FastAPI, boards: FakeBoards) -> None:
    runner = app.state.sync_runner
    runner.connector_factory = boards.connector_factory()
    runner.executor = InlineExecutor()


def subscribe(
    client: TestClient, source_type: str, token: str, **extra: Any
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/sources",
        json={"source_type": source_type, "board_token": token, **extra},
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def sync(client: TestClient, source_id: str) -> dict[str, Any]:
    response = client.post(f"/api/v1/sources/{source_id}/sync")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body
