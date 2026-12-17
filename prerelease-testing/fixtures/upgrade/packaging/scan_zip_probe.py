"""Call reflex-hosting-cli's scan archive builder on a sample tree, offline (no login, no upload). usage: scan_zip_probe.py <workdir>"""
import io, os, sys, zipfile
from pathlib import Path
import reflex_cli
assert "/envs/" in reflex_cli.__file__, reflex_cli.__file__
from reflex_cli.v2.scan import _zip_app_source

root = Path(sys.argv[1]) / "scan_sample"; outside = Path(sys.argv[1]) / "outside_secret.txt"
outside.write_text("OUTSIDE-SECRET")
files = {
    "app/app.py": "x=1", "rxconfig.py": "c", ".env": "SECRET=1", ".env.local": "S=2", "app/.env": "S=3",
    ".secrets/key.txt": "k", ".git/config": "g", ".web/page.js": "w", "node_modules/m.js": "m", "venv/lib.py": "v",
    "env/lib/site.py": "virtualenv-named-env", "reflex.db": "SQLite format 3\x00 user rows", "secrets.json": "{}",
    "id_rsa.pem": "-----BEGIN", "assets/logo.svg": "<svg/>", "big.bin": "x" * 1_000_001,
}
for rel, content in files.items():
    p = root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(content)
(root / "link_to_outside.txt").unlink(missing_ok=True); (root / "link_to_outside.txt").symlink_to(outside)
(root / "linkdir").unlink(missing_ok=True); (root / "linkdir").symlink_to(Path(sys.argv[1]) / "dl", target_is_directory=True)
data = _zip_app_source(root)
names = sorted(zipfile.ZipFile(io.BytesIO(data)).namelist())
print("archived:", names)
print("dotfiles archived:", [n for n in names if any(part.startswith(".") for part in n.split("/"))])
z = zipfile.ZipFile(io.BytesIO(data))
if "link_to_outside.txt" in names: print("symlink content:", z.read("link_to_outside.txt"))
