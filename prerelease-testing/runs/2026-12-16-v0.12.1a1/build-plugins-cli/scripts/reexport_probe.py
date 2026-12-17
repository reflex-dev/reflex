import os, reflex
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in reflex.__file__, reflex.__file__
import reflex.plugins as rp
import reflex_base.plugins as bp
names = ["PostCompileContext", "PostBuildContext", "PostFrontendCompileContext", "PageDefinition"]
for n in names:
    a = getattr(rp, n, None)
    print(n, "reflex.plugins:", a is not None, "| same object as reflex_base:", a is getattr(bp, n, object()), "| in __all__:", n in rp.__all__)
from reflex.plugins import PostCompileContext, PostBuildContext, PostFrontendCompileContext, PageDefinition  # noqa
from reflex_base.plugins import PostCompileContext as B1, PageDefinition as B2  # noqa
print("rx.plugins is reflex.plugins:", reflex.plugins is rp)
missing = [n for n in bp.__all__ if n not in rp.__all__]
print("reflex_base.plugins.__all__ not re-exported by reflex.plugins:", missing)
