"""#8269 probe: computed vars that reach dynamic route args indirectly."""

import os

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__


class Owner(rx.State):
    def _pid(self) -> str:
        return self.pid  # type: ignore[attr-defined]

    def _tid(self) -> str:
        return self.tid  # type: ignore[attr-defined]


class Mid(rx.State):
    async def _via_owner(self) -> str:
        o = await self.get_state(Owner)
        return o._pid()


class Reader(rx.State):
    n: int = 0

    @rx.var
    async def via_get_state(self) -> str:
        return (await self.get_state(Owner))._pid()

    @rx.var
    async def via_get_state_tid(self) -> str:
        # the LAST registered arg, through another state
        return (await self.get_state(Owner))._tid()

    @rx.var
    async def via_two_hops(self) -> str:
        m = await self.get_state(Mid)
        return await m._via_owner()

    @rx.var
    def direct_qid(self) -> str:
        return self.qid  # type: ignore[attr-defined]

    @rx.var
    def two_args(self) -> str:
        return f"{self.pid}/{self.qid}"  # type: ignore[attr-defined]

    @property
    def qprop(self) -> str:
        return self.qid  # type: ignore[attr-defined]

    @rx.var
    def via_property(self) -> str:
        return self.qprop

    @rx.var(deps=["rid"], auto_deps=False)
    def explicit_rid(self) -> str:
        return getattr(self, "rid")

    @rx.var
    def via_backend_cv(self) -> str:
        return self._bk_rid

    @rx.var(backend=True)
    def _bk_rid(self) -> str:
        return "bk:" + self.rid  # type: ignore[attr-defined]

    @rx.var
    def extra_cv(self) -> str:
        return f"{self.extra}:{self.pid}"  # type: ignore[attr-defined]

    @rx.event
    def bump(self):
        self.n += 1


class ReaderChild(Reader):
    @rx.var
    def child_reads_parent_cv(self) -> str:
        return "c:" + self.direct_qid

    @rx.var
    async def child_via_get_state(self) -> str:
        return "c:" + (await self.get_state(Owner))._tid()


class PidMixin(rx.State, mixin=True):
    @rx.var
    def mixin_pid(self) -> str:
        return "m:" + self.pid  # type: ignore[attr-defined]


class UsesMixin(PidMixin, rx.State):
    pass


class Base1(rx.State):
    @rx.var
    def inh_rid(self) -> str:
        return "i:" + self.rid  # type: ignore[attr-defined]


class Child1(Base1):
    pass


class Shadow(rx.State):
    fallback: str = "fb"

    @property
    def sid(self) -> str:  # replaced by the route arg `sid`
        return self.fallback

    @rx.var
    def shown_sid(self) -> str:
        return "s:" + self.sid


class Slug(rx.State):
    @rx.var
    def slug_cv(self) -> str:
        return "/".join(self.splat)  # type: ignore[attr-defined]


class Card(rx.ComponentState):
    @rx.var
    def card_pid(self) -> str:
        return "card:" + self.pid  # type: ignore[attr-defined]

    @classmethod
    def get_component(cls, **props):
        return rx.text(cls.card_pid, **props)


Reader.add_var("extra", str, "x")

card = Card.create(id="card_pid")

IDS = {
    "via_get_state": Reader.via_get_state,
    "via_get_state_tid": Reader.via_get_state_tid,
    "via_two_hops": Reader.via_two_hops,
    "direct_qid": Reader.direct_qid,
    "two_args": Reader.two_args,
    "via_property": Reader.via_property,
    "explicit_rid": Reader.explicit_rid,
    "via_backend_cv": Reader.via_backend_cv,
    "extra_cv": Reader.extra_cv,
    "child_reads_parent_cv": ReaderChild.child_reads_parent_cv,
    "child_via_get_state": ReaderChild.child_via_get_state,
    "mixin_pid": UsesMixin.mixin_pid,
    "inh_rid": Child1.inh_rid,
    "shown_sid": Shadow.shown_sid,
    "slug_cv": Slug.slug_cv,
}

LINKS = ["/p/1", "/p/2", "/p/3", "/q/1", "/q/2", "/r/1", "/r/2", "/t/1", "/t/2",
         "/s/1", "/s/2", "/x/a/b", "/x/c", "/multi/1/2", "/multi/3/4"]


def panel():
    return rx.vstack(
        rx.hstack(*[rx.link(l, href=l, id="nav" + l.replace("/", "_")) for l in LINKS]),
        rx.text(rx.State.is_hydrated.to_string(), id="hydrated"),
        rx.text(rx.State.router.page.raw_path, id="raw_path"),
        *[rx.text(v, id=k) for k, v in IDS.items()],
        card,
        rx.button("bump", on_click=Reader.bump, id="bump"),
    )


ROUTES = {
    "p": "/p/[pid]",
    "q": "/q/[qid]",
    "r": "/r/[rid]",
    "s": "/s/[sid]",
    "x": "/x/[[...splat]]",
    "multi": "/multi/[pid]/[qid]",
    "t": "/t/[tid]",
}
app = rx.App()
app.add_page(panel, route="/")
for key in os.environ.get("RT_ORDER", "p,q,r,s,x,multi,t").split(","):
    app.add_page(panel, route=ROUTES[key])
