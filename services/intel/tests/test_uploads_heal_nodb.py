"""The file checks behind the self-heal in /complete, without a database (the DB cases are in test_real_uploads.py)."""
from real_api import uploads


class FakeConn:
    def __init__(self):
        self.sql = []

    def execute(self, sql, params=()):
        self.sql.append((sql, params))


def test_file_ok_needs_a_regular_file_of_the_recorded_size(tmp_path):
    f = tmp_path / "a.pcap"
    assert not uploads._file_ok({"path": str(f), "size_bytes": 3})  # missing
    f.write_bytes(b"ab")
    assert not uploads._file_ok({"path": str(f), "size_bytes": 3})  # wrong size
    f.write_bytes(b"abc")
    assert uploads._file_ok({"path": str(f), "size_bytes": 3})
    assert not uploads._file_ok({"path": str(tmp_path), "size_bytes": 3})  # a folder


def test_heal_moves_the_new_file_to_the_earlier_path(tmp_path):
    new = tmp_path / "new.pcap"
    new.write_bytes(b"abc")
    old = tmp_path / "sub" / "old.pcap"
    old.parent.mkdir()
    old.write_bytes(b"a")  # cut short
    conn = FakeConn()
    uploads._heal(conn, {"id": "ra1", "path": str(old), "size_bytes": 3}, new)
    assert old.read_bytes() == b"abc" and not new.exists() and conn.sql == []


def test_heal_repoints_the_earlier_row_when_the_move_fails(tmp_path, monkeypatch):
    new = tmp_path / "new.pcap"
    new.write_bytes(b"abc")
    monkeypatch.setattr(uploads.shutil, "move", lambda *a: (_ for _ in ()).throw(OSError("read-only")))
    conn = FakeConn()
    uploads._heal(conn, {"id": "ra1", "path": str(tmp_path / "old.pcap"), "size_bytes": 3}, new)
    assert new.exists()
    assert [p[0] for _, p in conn.sql] == [str(new), str(new.resolve())]
