import pytest

from todo import store


def test_add_list_done():
    db = store.connect()
    a = store.add(db, " Buy milk ")
    store.add(db, "Walk dog")
    assert a == {"id": 1, "title": "Buy milk", "done": False}
    assert [t["title"] for t in store.all_todos(db)] == ["Buy milk", "Walk dog"]
    assert store.mark_done(db, 1)["done"] is True
    assert store.mark_done(db, 99) is None


def test_title_required():
    with pytest.raises(ValueError):
        store.add(store.connect(), "  ")
