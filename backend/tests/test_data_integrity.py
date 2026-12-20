"""
Data integrity: database constraints, foreign keys, soft delete / restore / purge,
files and rows staying in step, and migrations matching the models.
"""
import pytest

from tests.conftest import LEAVE_TEXT, make_docx, upload


@pytest.fixture()
def db(client):
    from app.database.connection import SessionLocal
    s = SessionLocal()
    yield s
    s.rollback()
    s.close()


def test_check_constraints_reject_bad_values(db, jaya, client):
    from sqlalchemy.exc import IntegrityError
    from app.database.models import Document
    doc_id = upload(client, jaya, "c.docx", make_docx(LEAVE_TEXT)).json()["documents"][0]["id"]
    doc = db.get(Document, doc_id)
    for field, bad in (("status", "MAYBE"), ("risk_score", 140), ("confidence", 1.7)):
        setattr(doc, field, bad)
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
        doc = db.get(Document, doc_id)


def test_foreign_keys_are_enforced(db, client, jaya):
    from sqlalchemy.exc import IntegrityError
    from app.database.models import Notification, User
    db.add(Notification(user_id=999999, message="orphan", level="info"))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
    owner = db.query(User).filter_by(email="jaya@lexora-demo.in").one()
    db.delete(owner)                                     # owns documents -> ON DELETE RESTRICT
    with pytest.raises(IntegrityError):
        db.flush()


def test_unique_email_case_insensitive(client, admin):
    r = client.post("/api/users", headers=admin, json={"name": "Dup", "email": "JAYA@lexora-demo.in",
                                                       "password": "Abcdef123"})
    assert r.status_code == 409 and r.json()["code"] == "email_taken"


def test_soft_delete_restore_purge(client, admin, jaya):
    from app.config import settings
    from app.database.connection import SessionLocal
    from app.database.models import Document
    doc = upload(client, jaya, "trash.docx", make_docx(LEAVE_TEXT)).json()["documents"][0]
    with SessionLocal() as s:
        path = settings.upload_dir / s.get(Document, doc["id"]).storage_key
    assert path.exists()

    assert client.delete(f"/api/documents/{doc['id']}", headers=jaya).status_code == 204
    ids = [d["id"] for d in client.get("/api/documents?page_size=200", headers=jaya).json()["items"]]
    assert doc["id"] not in ids                                                     # hidden...
    trash = client.get("/api/documents?deleted=true&page_size=200", headers=admin).json()["items"]
    assert doc["id"] in [d["id"] for d in trash] and path.exists()                  # ...but not lost

    assert client.post(f"/api/documents/{doc['id']}/restore", headers=admin).json()["deleted_at"] is None
    assert client.delete(f"/api/documents/{doc['id']}/purge", headers=admin).status_code == 409   # not in trash
    client.delete(f"/api/documents/{doc['id']}", headers=admin)
    assert client.delete(f"/api/documents/{doc['id']}/purge", headers=admin).status_code == 204
    assert not path.exists()
    assert client.get(f"/api/documents/{doc['id']}", headers=admin).status_code == 404
    log = client.get(f"/api/reports/audit?entity_type=document&entity_id={doc['id']}", headers=admin).json()["items"]
    assert {"document.delete", "document.restore", "document.purge"} <= {a["action"] for a in log}


def test_bulk_delete(client, admin, jaya):
    ids = [upload(client, jaya, f"b{i}.docx", make_docx(LEAVE_TEXT + f" copy {i}")).json()["documents"][0]["id"]
           for i in range(2)]
    r = client.post("/api/documents/bulk/delete", headers=admin, json={"ids": ids + [999999]})
    assert sorted(r.json()["deleted"]) == sorted(ids) and r.json()["skipped"] == [999999]


def test_data_survives_restart(client, jaya):
    from fastapi.testclient import TestClient
    from app.main import app
    before = client.get("/api/documents?page_size=200", headers=jaya).json()["items"]
    with TestClient(app) as fresh:
        after = fresh.get("/api/documents?page_size=200", headers=jaya).json()["items"]
    assert [d["id"] for d in after] == [d["id"] for d in before]


def test_migrations_match_models(tmp_path):
    """Alembic 'upgrade head' on an empty database produces exactly the schema in models.py."""
    pytest.importorskip("alembic")
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine
    from app.database.base import Base
    from app.database.migrate import alembic_config
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = alembic_config()
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    eng = create_engine(url)
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == [], f"models.py and migrations differ: {diff}"
    command.downgrade(cfg, "base")
