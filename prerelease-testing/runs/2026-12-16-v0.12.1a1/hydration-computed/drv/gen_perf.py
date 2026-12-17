"""Generate perf/perf/perf.py: N states x M cvars, N dynamic routes (one arg each)."""
import sys

N = int(sys.argv[1]) if len(sys.argv) > 1 else 50
M = int(sys.argv[2]) if len(sys.argv) > 2 else 8
out = ['"""generated perf app"""', "import os", "import time", "import reflex as rx",
       "assert f\"/envs/{os.environ.get('EXPECT_VENV', 'new')}/\" in rx.__file__, rx.__file__", ""]
for i in range(N):
    out.append(f"class S{i}(rx.State):")
    out.append(f"    v{i}: int = {i}")
    out.append(f"    items{i}: list[int] = [1, 2, 3]")
    out.append(f"    def _helper{i}(self) -> str:\n        return str(self.arg{i}) + str(self.v{i})")
    for j in range(M):
        if j % 4 == 0:
            out.append(f"    @rx.var\n    def c{i}_{j}(self) -> int:\n        return self.v{i} + {j}")
        elif j % 4 == 1:
            out.append(f"    @rx.var\n    def c{i}_{j}(self) -> list[int]:\n        return [x * {j} for x in self.items{i} if x > self.v{i} % 3]")
        elif j % 4 == 2:
            k = (i + 1) % N
            out.append(f"    @rx.var\n    async def c{i}_{j}(self) -> str:\n        o = await self.get_state(S{k})\n        return o._helper{k}() + str(self.v{i})")
        else:
            out.append(f"    @rx.var\n    def c{i}_{j}(self) -> str:\n        return self._helper{i}() + str(self.c{i}_0)")
    out.append("")
out.append("def page():\n    return rx.text('x')\n")
out.append("app = rx.App()")
out.append("_t0 = time.perf_counter()")
out.append(f"for i in range({N}):\n    app.add_page(page, route=f'/r{{i}}/[arg{{i}}]')")
out.append("ADD_PAGE_S = time.perf_counter() - _t0")
open("perf/perf/perf.py", "w").write("\n".join(out) + "\n")
print("wrote", N, "states", N * M, "cvars")
