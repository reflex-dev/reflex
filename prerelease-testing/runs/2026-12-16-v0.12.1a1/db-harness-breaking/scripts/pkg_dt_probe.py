"""PKG-08/09: run inside the app dir after `reflex db migrate`; insert aware datetime via rx.session, read back."""
import os, sys, datetime as dt
sys.path.insert(0, os.getcwd())
import reflex as rx
assert f"/envs/{os.environ['EXPECT_VENV']}/" in rx.__file__, rx.__file__
from dbapp.models import Post
import sqlalchemy as sa
with rx.session() as s:
    s.add(Post(title="t", created_at=dt.datetime.now(dt.timezone.utc))); s.commit()
    p = s.exec(sa.select(Post)).first()[0]
    print("tzinfo:", p.created_at.tzinfo, "delta_ok:", (dt.datetime.now(dt.timezone.utc) - p.created_at).total_seconds() < 60)
