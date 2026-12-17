"""#8260: a mixin that restates an inherited var with another type (no default) warns via logger, no console.warn deprecation."""
import os
import reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
print("--- defining classes")

class Base(rx.State):
    count: int = 0

class Uses(rx.State, mixin=True):
    count: str  # restated without a default, different type

    @rx.event
    def show(self):
        return rx.console_log(self.count)

class Page(Uses, Base):
    pass

print("--- done", [k for k in Page.__fields__ if k == "count"], Page.__fields__["count"].annotated_type if hasattr(Page.__fields__["count"], "annotated_type") else "")
