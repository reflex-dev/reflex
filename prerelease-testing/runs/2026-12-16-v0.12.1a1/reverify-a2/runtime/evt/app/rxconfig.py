import os
import reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', 'a2')}/" in rx.__file__, rx.__file__
config = rx.Config(app_name="ev14", disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"])
