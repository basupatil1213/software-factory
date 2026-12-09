import os

import pytest

os.environ.setdefault("FACTORY_DATABASE_URL", "postgresql:///factory_test")


@pytest.fixture(autouse=True)
def empty_status_tables():
    from pipeline import status
    status.init()
    with status.connect() as c:
        c.execute("TRUNCATE factory.feedback, factory.handoffs, factory.runs, factory.items")
