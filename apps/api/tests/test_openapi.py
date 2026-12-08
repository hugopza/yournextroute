from app.openapi_export import OPENAPI_PATH, build_openapi, render


def test_committed_openapi_is_up_to_date() -> None:
    committed = OPENAPI_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert committed == render(), "Run: uv run python -m app.openapi_export"


def test_every_operation_has_an_explicit_operation_id() -> None:
    spec = build_openapi()
    ids = [
        op["operationId"]
        for path in spec["paths"].values()
        for op in path.values()
        if isinstance(op, dict) and "operationId" in op
    ]
    operations = sum(len(p) for p in spec["paths"].values())
    assert len(ids) == operations
    assert len(set(ids)) == len(ids)
    assert all("_api_" not in i for i in ids)  # not FastAPI's generated ids
