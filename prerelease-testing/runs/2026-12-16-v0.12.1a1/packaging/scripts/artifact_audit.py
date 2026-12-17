"""Audit wheels/sdists: metadata sanity, license files, stray files, sizes. usage: artifact_audit.py <file>..."""
import email.parser, os, re, sys, tarfile, zipfile
STRAY = re.compile(r"(^|/)(tests?/|\.web/|node_modules/|__pycache__/|\.pytest_cache/|\.ruff_cache/|\.mypy_cache/|\.git/|\.venv/|\.DS_Store$|\.env$|\.env\.|[^/]*\.pyc$|[^/]*\.db$|\.states/|reflex\.lock/|[^/]*\.log$|\.coverage)")
for f in sys.argv[1:]:
    size = os.path.getsize(f)
    if f.endswith(".whl"):
        z = zipfile.ZipFile(f); names = z.namelist()
        meta = next(n for n in names if n.endswith(".dist-info/METADATA")); raw = z.read(meta).decode()
        lic = [n for n in names if "/licenses/" in n or re.search(r"(^|/)(LICENSE|COPYING|NOTICE)", n)]
    else:
        t = tarfile.open(f); names = t.getnames()
        top = names[0].split("/")[0]; raw = t.extractfile(f"{top}/PKG-INFO").read().decode()
        names = [n[len(top) + 1:] for n in names if "/" in n]
        lic = [n for n in names if re.search(r"(^|/)(LICENSE|COPYING|NOTICE)", n)]
    m = email.parser.Parser().parsestr(raw)
    stray = sorted({n for n in names if STRAY.search(n)})
    print(f"{os.path.basename(f)}  size={size}  files={len(names)}")
    print(f"   Metadata-Version={m['Metadata-Version']} Requires-Python={m['Requires-Python']} License={m['License']} License-Expression={m['License-Expression']} License-File={m.get_all('License-File')}")
    print(f"   DevStatus={[c for c in (m.get_all('Classifier') or []) if 'Status' in c]} Py={[c.split('::')[-1].strip() for c in (m.get_all('Classifier') or []) if re.search(r'Python :: 3\.\d+$', c)]}")
    print(f"   license files in artifact: {lic}")
    print(f"   description length={len(m.get_payload() or '')}  summary={m['Summary']!r}")
    if stray: print(f"   STRAY: {stray[:25]}{' ...' if len(stray) > 25 else ''} ({len(stray)})")
