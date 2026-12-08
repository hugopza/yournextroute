import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import VERSION, create_app


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_health_without_database() -> None:
    settings = Settings(database_url=None)
    transport = ASGITransport(app=create_app(settings))

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": VERSION}
