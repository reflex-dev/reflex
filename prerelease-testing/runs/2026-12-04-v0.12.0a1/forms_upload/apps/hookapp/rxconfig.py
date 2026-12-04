import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
import reflex as rx
from hookplug import HookPlugin

config = rx.Config(app_name="hookapp", plugins=[HookPlugin()])
