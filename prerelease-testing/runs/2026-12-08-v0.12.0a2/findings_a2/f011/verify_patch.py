"""Add the verifier's `verify_hint` bg handler + peer-token plumbing to a copy of bgapp."""
import sys
from pathlib import Path

f = Path(sys.argv[1])
src = f.read_text()
handler = '''
    peer_token: str = ""

    @rx.event
    def set_peer(self, v: str):
        self.peer_token = v

    @rx.event(background=True)
    async def verify_hint(self):
        """VERIFIER: does following the ImmutableStateError hint (`async with self`) actually work?"""
        out = []
        tok = self.router.session.client_token
        s = await rx.get_state(tok, Other)
        o = await self.get_state(Other)
        out.append(f"V0 same token: rx.get_state is self.get_state -> {s is o}")
        try:
            s.value = -1
            out.append("VA rx.get_state(own token) write outside: NO ERROR")
        except Exception as e:  # noqa: BLE001
            out.append(f"VA rx.get_state(own token) write outside: {_exc(e)}")
        try:
            async with self:
                s.value += 1
                out.append(f"VA hint `async with self` then write rx.get_state(own token) result: ok -> {s.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"VA hint `async with self` then write rx.get_state(own token) result: {_exc(e)}")
        try:
            async with s:
                s.value += 1
                out.append(f"VA `async with s`: ok -> {s.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"VA `async with s`: {_exc(e)}")
        try:
            o.value = -2
            out.append("VB self.get_state write outside: NO ERROR")
        except Exception as e:  # noqa: BLE001
            out.append(f"VB self.get_state write outside: {_exc(e)}")
        try:
            async with self:
                o.value += 1
                out.append(f"VB hint `async with self` then write self.get_state result: ok -> {o.value}")
        except Exception as e:  # noqa: BLE001
            out.append(f"VB hint `async with self` then write self.get_state result: {_exc(e)}")
        for label, ftok in (("peer tab token", self.peer_token), ("fabricated token", "verify-foreign-token")):
            if not ftok:
                out.append(f"VC {label}: skipped (empty)")
                continue
            try:
                s2 = await rx.get_state(ftok, Other)
            except Exception as e:  # noqa: BLE001
                out.append(f"VC {label} rx.get_state: {_exc(e)}")
                continue
            try:
                s2.value = 5
                out.append(f"VC {label} write outside: NO ERROR")
            except Exception as e:  # noqa: BLE001
                out.append(f"VC {label} write outside: {_exc(e)}")
            try:
                async with self:
                    s2.value = 5
                    out.append(f"VC {label} hint `async with self` then write: ok -> {s2.value}")
            except Exception as e:  # noqa: BLE001
                out.append(f"VC {label} hint `async with self` then write: {_exc(e)}")
            try:
                async with s2:
                    s2.value = 6
                    out.append(f"VC {label} `async with s2`: ok -> {s2.value}")
            except Exception as e:  # noqa: BLE001
                out.append(f"VC {label} `async with s2`: {_exc(e)}")
        try:
            self.counter = 99
            out.append("VD self write outside: NO ERROR")
        except Exception as e:  # noqa: BLE001
            out.append(f"VD self write outside: {_exc(e)}")
        async with self:
            self.log.extend(out)

    @rx.event(background=True)
    async def await_fg(self):'''
anchor = "\n    @rx.event(background=True)\n    async def await_fg(self):"
assert src.count(anchor) == 1
src = src.replace(anchor, handler, 1)
btn_anchor = '            btn("get_state_flow", BgState.get_state_flow),\n'
assert src.count(btn_anchor) == 1
src = src.replace(btn_anchor, btn_anchor + '            btn("verify_hint", BgState.verify_hint),\n'
                  '            rx.text.span(BgState.router.session.client_token, id="mytok"),\n'
                  '            rx.input(id="peer", on_blur=BgState.set_peer),\n', 1)
f.write_text(src)
print("patched")
