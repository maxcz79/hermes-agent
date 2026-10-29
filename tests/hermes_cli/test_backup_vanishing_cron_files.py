"""Cron retention may remove runtime output after the backup scan."""
from argparse import Namespace
import zipfile

import pytest

from hermes_cli import backup


@pytest.mark.parametrize("rel", [
    "cron/output/job/run.md",
    "cron/external-workers/worker.stderr",
])
def test_vanished_cron_runtime_file_does_not_fail_backup(tmp_path, monkeypatch, capsys, rel):
    home = tmp_path / "home"
    path = home / rel
    path.parent.mkdir(parents=True)
    path.write_text("temporary output")
    (home / "config.yaml").write_text("model: {}\n")
    archive = tmp_path / "backup.zip"
    original = backup._iter_backup_files

    def scan_then_remove(*args, **kwargs):
        entries = list(original(*args, **kwargs))
        path.unlink()
        return iter(entries)

    monkeypatch.setattr(backup, "_iter_backup_files", scan_then_remove)
    monkeypatch.setattr(backup, "_collect_external_entries", lambda: ([], []))
    assert backup._run_backup_locked(Namespace(output=str(archive), keep=0), home) is True
    with zipfile.ZipFile(archive) as zf:
        assert zf.testzip() is None
        assert "config.yaml" in zf.namelist()
        assert rel not in zf.namelist()
    assert "Skipped vanished cron runtime file" in capsys.readouterr().out


@pytest.mark.parametrize("rel", ["config.yaml", "cron/jobs.json", "sessions/session.json"])
def test_vanished_persistent_file_still_fails_backup(tmp_path, monkeypatch, rel):
    home = tmp_path / "home"
    path = home / rel
    path.parent.mkdir(parents=True)
    path.write_text("important state")
    original = backup._iter_backup_files

    def scan_then_remove(*args, **kwargs):
        entries = list(original(*args, **kwargs))
        path.unlink()
        return iter(entries)

    monkeypatch.setattr(backup, "_iter_backup_files", scan_then_remove)
    monkeypatch.setattr(backup, "_collect_external_entries", lambda: ([], []))
    assert backup._run_backup_locked(Namespace(output=str(tmp_path / "backup.zip"), keep=0), home) is False


def test_sqlite_snapshot_error_is_not_suppressed_in_runtime_tree(tmp_path, monkeypatch):
    home = tmp_path / "home"
    path = home / "cron/output/job/state.db"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"snapshot input")

    def missing_snapshot(*args):
        raise FileNotFoundError("snapshot disappeared")

    monkeypatch.setattr(backup, "_zip_sqlite_snapshot", missing_snapshot)
    monkeypatch.setattr(backup, "_collect_external_entries", lambda: ([], []))
    assert backup._run_backup_locked(Namespace(output=str(tmp_path / "backup.zip"), keep=0), home) is False


def test_permission_error_in_cron_output_still_fails_backup(tmp_path, monkeypatch):
    home = tmp_path / "home"
    path = home / "cron/output/job/run.md"
    path.parent.mkdir(parents=True)
    path.write_text("output")
    original = backup._write_zip_file

    def deny(zf, source, arcname):
        if source == path:
            raise PermissionError("cannot read")
        return original(zf, source, arcname)

    monkeypatch.setattr(backup, "_write_zip_file", deny)
    monkeypatch.setattr(backup, "_collect_external_entries", lambda: ([], []))
    assert backup._run_backup_locked(Namespace(output=str(tmp_path / "backup.zip"), keep=0), home) is False
