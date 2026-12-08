import logging
import os

import reflex as rx

# The user's DEBUG-level handler on the reflex logger, attached from rxconfig.py (loaded before reflex configures logging).
_rlog = logging.getLogger("reflex")
if not any(getattr(h, "_qa_cfg", False) for h in _rlog.handlers):
    _h = logging.FileHandler(os.path.join(os.environ.get("LOGAPP_OUT", "."), "user_reflex_cfg.log"))
    _h.setFormatter(logging.Formatter("%(process)d %(name)s %(levelname)s %(message)s"))
    _h.setLevel(logging.DEBUG)
    _h._qa_cfg = True
    _rlog.addHandler(_h)

config = rx.Config(app_name="logapp", disable_plugins=[rx.plugins.SitemapPlugin], plugins=[rx.plugins.RadixThemesPlugin()])
