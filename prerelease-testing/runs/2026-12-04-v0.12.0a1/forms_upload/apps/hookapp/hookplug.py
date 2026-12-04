"""A plugin that logs which lifecycle hooks ran, with the process and REFLEX_SKIP_COMPILE."""
import os
import time

from reflex_base.plugins.base import Plugin

LOG = os.path.join(os.path.dirname(__file__), "hooks.log")


def _log(name, context):
    with open(LOG, "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} pid={os.getpid()} {name} keys={sorted(context)} skip={os.environ.get('REFLEX_SKIP_COMPILE')}\n")


class HookPlugin(Plugin):
    def pre_compile(self, **context):
        _log("pre_compile", context)

    def post_frontend_compile(self, **context):
        _log("post_frontend_compile", context)

    def post_compile(self, **context):
        _log("post_compile", context)
