import os

import pytest

os.environ.setdefault("FACTORY_DATABASE_URL", "postgresql:///factory_test")


@pytest.fixture(autouse=True)
def empty_status_tables():
    from pipeline import status
    status.init()
    with status.connect() as c:
        c.execute("TRUNCATE factory.feedback, factory.handoffs, factory.runs, factory.items")


@pytest.fixture(autouse=True)
def no_notifications(monkeypatch):
    """Tests run hundreds of items: none may pop a real notification."""
    from pipeline import notify
    sent = []
    monkeypatch.setattr(notify, "_desktop", lambda title, text: sent.append((title, text)))
    monkeypatch.setattr(notify, "_slack", lambda url, title, text: sent.append((title, text)))
    return sent
