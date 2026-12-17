"""Edge cases for *.db exclusion in reflex_cli.v2.scan._zip_app_source (offline). usage: scan_db_edge.py <workdir>"""
import io, sys, zipfile
from pathlib import Path
import reflex_cli
assert "/envs/rv-pkg-hcli-" in reflex_cli.__file__, reflex_cli.__file__
from reflex_cli.v2.scan import _zip_app_source
root = Path(sys.argv[1]) / "scan_db_edge"
for rel in ["rxconfig.py", "app/app.py", "reflex.db", "data/app.db", "UPPER.DB", "reflex.db-wal", "reflex.db-journal", "store.sqlite", "store.sqlite3", "notes.db.txt"]:
    p = root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("x")
print("archived:", sorted(zipfile.ZipFile(io.BytesIO(_zip_app_source(root))).namelist()))
