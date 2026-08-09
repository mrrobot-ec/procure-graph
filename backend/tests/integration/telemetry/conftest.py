def pytest_configure(config) -> None:
    config.addinivalue_line("markers", "integration: no-external-service integration probe")
