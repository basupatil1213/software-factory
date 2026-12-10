"""The three knowledge stores behave the same through the agents' tools."""
import psycopg
import pytest

from pipeline import config, knowledge, status


def stores(tmp_path):
    yield knowledge.Files(tmp_path / "knowledge")
    url = status.URL  # the test database
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS knowledge CASCADE")
    yield knowledge.Postgres(url)


@pytest.mark.parametrize("kind", ["files", "postgres"])
def test_a_store_saves_finds_and_reads_pages(tmp_path, kind):
    store = list(stores(tmp_path))[0 if kind == "files" else 1]
    assert store.init() == "created" and store.init() == "exists"
    store.write("areas/payments", "# Payments\nStripe card payments. Source: api/pay.py:1-40")
    store.write("areas/search", "# Search\nTitle search over todos. Source: api/todo/store.py:10")
    assert store.read("areas/payments").startswith("# Payments")
    assert store.read("areas/nothing") is None
    assert [h["page"] for h in store.search("stripe payments")] == ["areas/payments"]
    store.write("areas/payments", "# Payments\nNow with refunds.")
    assert "refunds" in store.read("Areas/Payments.md")  # names are normalised


@pytest.mark.parametrize("bad", ["../etc/passwd", "/abs", "a//b", "a/../b", ""])
def test_page_names_cannot_leave_the_store(tmp_path, bad):
    with pytest.raises(ValueError):
        knowledge.Files(tmp_path).write(bad, "x")


def test_config_picks_the_store(tmp_path):
    base = "project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n"
    (tmp_path / "factory.yaml").write_text(base)
    cfg = config.load(tmp_path / "factory.yaml")
    assert cfg.knowledge_store == "files" and cfg.knowledge_path == tmp_path.resolve() / "knowledge"
    (tmp_path / "factory.yaml").write_text(base + "knowledge: {store: postgres}\n")
    with pytest.raises(config.ConfigError, match="knowledge.url"):
        config.load(tmp_path / "factory.yaml")
    (tmp_path / "factory.yaml").write_text(base + "knowledge: {store: sqlite}\n")
    with pytest.raises(config.ConfigError, match="not one of"):
        config.load(tmp_path / "factory.yaml")
