import os, reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
for kw in ({"frontend_css_minifier": "bogus"}, {"transport": "bogus"}, {"state_manager_mode": "bogus"}):
    try:
        c = rx.Config(app_name="x", **kw)
        print(kw, "ACCEPTED ->", {k: getattr(c, k, None) for k in kw})
    except Exception as e:
        print(kw, "REJECTED:", type(e).__name__, e)
