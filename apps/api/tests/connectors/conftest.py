import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "live: opt-in real job board smoke test (select with -m live)"
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    if config.getoption("markexpr") != "live":
        for item in items:
            if item.get_closest_marker("live"):
                item.add_marker(
                    pytest.mark.skip(reason="Live board checks require -m live.")
                )
