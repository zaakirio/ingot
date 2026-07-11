"""Read a live SQLite database without touching it.

Cursor and OpenCode keep their state in SQLite databases that the running
application may hold open in WAL mode. Opening those files directly, even
read-only, can create or recover WAL side files. Instead the database (and
its -wal/-shm siblings, so uncheckpointed writes are included) is copied to
a temporary directory and the copy is opened; the original is only ever
read as plain bytes.
"""

import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def snapshot_connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    with tempfile.TemporaryDirectory(prefix="ingot-snapshot-") as tmp:
        copy = Path(tmp) / db_path.name
        shutil.copy2(db_path, copy)
        for suffix in ("-wal", "-shm"):
            sibling = db_path.with_name(db_path.name + suffix)
            if sibling.exists():
                shutil.copy2(sibling, copy.with_name(copy.name + suffix))
        conn = sqlite3.connect(copy)
        try:
            yield conn
        finally:
            conn.close()
