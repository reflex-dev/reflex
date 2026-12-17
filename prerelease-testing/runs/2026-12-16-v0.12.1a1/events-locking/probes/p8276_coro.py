"""#8276: "coroutine ... was never awaited" warnings and the process-wide warnings filter.

Run: EXPECT_VENV=new SM=memory $SB/envs/new/bin/python p8276_coro.py   (same with prev)
"""
import asyncio, gc, os, sys, warnings
import h, reflex as rx
from h import *

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__


class C(rx.State):
    n: int = 0
    explode: bool = False

    @rx.var
    async def a_async(self) -> str:
        return f"a{self.n}"

    @rx.var
    def b_raises(self) -> str:
        if self.explode:
            raise RuntimeError("computed boom")
        return f"b{self.n}"

    @rx.var
    async def z_async(self) -> str:
        return f"z{self.n}"

    @rx.event
    async def forgot_return(self):
        return asyncio.sleep(1)

    @rx.event
    async def forgot_yield(self):
        yield asyncio.sleep(1)

    @rx.event
    def bump(self):
        self.n += 1

    @rx.event
    def arm(self):
        self.explode = True
        self.n += 1

    @rx.event
    def disarm(self):
        self.explode = False

    @rx.event
    def do_repr(self):
        repr(self)
        str(self)


def collected(w):
    gc.collect(); gc.collect()
    out = sorted({str(x.message)[:90] for x in w if "never awaited" in str(x.message)})
    w.clear()
    return out


async def main():
    nfilters0 = len(warnings.filters)
    async with running() as (app, ns):
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            base = len(warnings.filters)

            async def step(name, spec):
                try:
                    await fire(app, "tok", spec)
                    r = "ok"
                except Exception as e:
                    r = f"RAISED {type(e).__name__}: {str(e)[:70]}"
                await asyncio.sleep(0.05)
                print(f"{name:34} {r:60} never-awaited={collected(w)} filters+{len(warnings.filters) - base}")

            await step("bump (async vars resolve)", C.bump())
            await step("do_repr", C.do_repr())
            await step("arm (computed var raises)", C.arm())
            await step("bump while armed", C.bump())
            await step("disarm", C.disarm())
            await step("forgot_return", C.forgot_return())
            await step("forgot_yield", C.forgot_yield())
            # a genuinely forgotten await of the same coroutine function, elsewhere in the process
            asyncio.sleep(0)
            print(f"{'unrelated forgotten asyncio.sleep':34} {'':60} never-awaited={collected(w)}  <- must warn; hidden if a filter was installed")
            st = C(_reflex_internal_init=True)
            repr(st)
            print(f"{'repr() of a fresh state':34} {'':60} never-awaited={collected(w)}")
            try:
                st.explode = True
                st.dict()
            except Exception as e:
                print(f"{'dict() of a raising state':34} RAISED {type(e).__name__:53} never-awaited={collected(w)}")
            else:
                print(f"{'dict() of a raising state':34} {'ok (raising var left out)':60} never-awaited={collected(w)}")
        print("filters in the 'ignore ... never awaited' form now installed process-wide:",
              [f[1].pattern for f in warnings.filters if f[0] == "ignore" and f[1] is not None and "never awaited" in f[1].pattern])
    sys.stdout.flush()
    os._exit(0)


asyncio.run(main())
