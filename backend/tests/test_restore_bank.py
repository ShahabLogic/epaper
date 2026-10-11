"""MEGA production turn Phase 8: restore_bank is insert-only by default; --replace archives, never deletes.

Runs on a temporary SQLite file migrated to head. Never touches backend/dev.db (asserted below).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "scripts"))
import restore_bank  # noqa: E402


@pytest.fixture()
def migrated_db(tmp_path):
    db = tmp_path / "restore.db"
    env = {**os.environ, "ALEMBIC_DATABASE_URL": f"sqlite:///{db}", "DATABASE_URL": f"sqlite:///{db}"}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True,
                   capture_output=True)
    return db


def _bank_file(tmp_path, db_path, n=None):
    """A bank export made from the migrated database (all rows when n is None, else the first n)."""
    from export_bank import export
    res = export(f"sqlite:///{db_path}", tmp_path / "src", "src")
    doc = json.loads(Path(res["bank"]).read_text(encoding="utf-8"))
    if n is not None:
        doc["questions"] = doc["questions"][:n]
    path = tmp_path / "bank_test.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path, doc["questions"]


def _q(db, sql, *params):
    """Run SQL with positional ? placeholders translated to named ones; commits writes."""
    names = {f"p{i}": v for i, v in enumerate(params)}
    text = sql
    for i in range(len(params)):
        text = text.replace("?", f":p{i}", 1)
    eng = sa.create_engine(f"sqlite:///{db}")
    with eng.begin() as c:
        res = c.execute(sa.text(text), names)
        rows = res.fetchall() if res.returns_rows else []
    eng.dispose()
    return rows


def test_insert_only_adds_missing_then_is_a_no_op(migrated_db, tmp_path):
    bank, rows = _bank_file(tmp_path, migrated_db, n=5)
    codes = [r["code"] for r in rows]
    # remove the five codes so the restore has something to insert
    for code in codes:
        _q(migrated_db, "DELETE FROM question_options WHERE question_id IN (SELECT id FROM questions WHERE code=?)", code)
        _q(migrated_db, "DELETE FROM questions WHERE code=?", code)
    url = f"sqlite:///{migrated_db}"
    first = restore_bank.run(bank, url, dry_run=False, replace=False, actor="test", backup_dir=tmp_path / "bk")
    assert first["inserted"] == 5 and first["updated"] == 0 and first["archived"] == 0
    second = restore_bank.run(bank, url, dry_run=False, replace=False, actor="test", backup_dir=tmp_path / "bk")
    assert second["inserted"] == 0 and second["already_present"] == len(rows)


def test_replace_archives_extra_rows_and_never_deletes(migrated_db, tmp_path):
    bank, rows = _bank_file(tmp_path, migrated_db)          # full bank, so --replace archives only the extra row
    first_code = rows[0]["code"]
    before_total = _q(migrated_db, "SELECT COUNT(*) FROM questions")[0][0]
    # the row keeps its id but its code no longer matches the bank, so it is an "extra" row
    _q(migrated_db, "UPDATE questions SET code='RT-EXTRA' WHERE code=?", first_code)
    url = f"sqlite:///{migrated_db}"
    out = restore_bank.run(bank, url, dry_run=False, replace=True, actor="test", backup_dir=tmp_path / "bk")
    assert out["inserted"] == 1 and out["archived"] == 1
    assert _q(migrated_db, "SELECT status FROM questions WHERE code='RT-EXTRA'")[0][0] == "archived"
    assert _q(migrated_db, "SELECT status FROM questions WHERE code=?", first_code)[0][0] != "archived"
    assert _q(migrated_db, "SELECT COUNT(*) FROM questions")[0][0] == before_total + 1  # nothing deleted
    actions = {r[0] for r in _q(migrated_db, "SELECT action FROM audit_log")}
    assert {"bank.restore.archive", "bank.restore"} <= actions


def test_dry_run_changes_nothing(migrated_db, tmp_path):
    bank, rows = _bank_file(tmp_path, migrated_db)          # full bank
    _q(migrated_db, "UPDATE questions SET code='RT-DRY' WHERE code=?", rows[0]["code"])
    out = restore_bank.run(bank, f"sqlite:///{migrated_db}", dry_run=True, replace=True, actor="test",
                           backup_dir=tmp_path / "bk")
    assert out["archived"] == 1 and out["inserted"] == 1
    assert _q(migrated_db, "SELECT COUNT(*) FROM audit_log")[0][0] == 0
    assert _q(migrated_db, "SELECT status FROM questions WHERE code='RT-DRY'")[0][0] != "archived"


def test_refuses_dev_db_without_signoff(tmp_path, monkeypatch):
    monkeypatch.delenv("PAPERDESK_ALLOW_DEV_DB_IMPORT", raising=False)
    bank = tmp_path / "b.json"
    bank.write_text(json.dumps({"format": "paperdesk-bank/1", "questions": []}), encoding="utf-8")
    with pytest.raises(SystemExit, match="owner sign-off"):
        restore_bank.run(bank, f"sqlite:///{BACKEND / 'dev.db'}", dry_run=True, replace=False,
                         actor="test", backup_dir=tmp_path)


def test_refuses_wrong_format(tmp_path):
    bank = tmp_path / "b.json"
    bank.write_text(json.dumps({"format": "other", "questions": []}), encoding="utf-8")
    with pytest.raises(SystemExit, match="not a bank export"):
        restore_bank.run(bank, f"sqlite:///{tmp_path / 'x.db'}", dry_run=True, replace=False,
                         actor="test", backup_dir=tmp_path)


def test_truncated_bank_refuses_large_archive(migrated_db, tmp_path):
    """A 5-row file with --replace would archive ~9,500 live rows: refused unless forced."""
    bank, _ = _bank_file(tmp_path, migrated_db, n=5)
    url = f"sqlite:///{migrated_db}"
    with pytest.raises(SystemExit, match="truncated bank file"):
        restore_bank.run(bank, url, dry_run=True, replace=True, actor="test", backup_dir=tmp_path / "bk")
    assert _q(migrated_db, "SELECT COUNT(*) FROM questions WHERE status='archived'")[0][0] == 0
