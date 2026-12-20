from collections.abc import Iterator

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import AppError
from app.main import create_app


@pytest.fixture
def error_client() -> Iterator[TestClient]:
    """An app with extra routes that fail on purpose."""
    app: FastAPI = create_app(Settings(env="test"))
    router = APIRouter()

    @router.get("/api/test/app-error")
    def raise_app_error() -> None:
        raise AppError("Course not found", code="course_not_found", status_code=404)

    @router.get("/api/test/crash")
    def crash() -> None:
        raise RuntimeError("boom")

    @router.get("/api/test/items/{item_id}")
    def get_item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    app.include_router(router)
    with TestClient(
        app, base_url="http://localhost:8000", raise_server_exceptions=False
    ) as client:
        yield client


def test_unknown_route_uses_error_format(error_client):
    response = error_client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "Not Found", "details": None}
    }


def test_app_error_uses_its_code_and_status(error_client):
    response = error_client.get("/api/test/app-error")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "course_not_found"
    assert response.json()["error"]["message"] == "Course not found"


def test_validation_error_lists_problems(error_client):
    response = error_client.get("/api/test/items/not-a-number")

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["loc"] == ["path", "item_id"]


def test_unexpected_error_is_logged_and_hidden(error_client, caplog):
    response = error_client.get("/api/test/crash")

    assert response.status_code == 500
    assert response.json()["error"] == {
        "code": "internal_error",
        "message": "An unexpected error occurred on the server.",
        "details": None,
    }
    assert "boom" not in response.text
    assert "Unhandled error" in caplog.text
