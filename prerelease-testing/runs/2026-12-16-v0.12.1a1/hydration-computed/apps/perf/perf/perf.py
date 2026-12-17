"""generated perf app"""
import os
import time
import reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__

class S0(rx.State):
    v0: int = 0
    items0: list[int] = [1, 2, 3]
    def _helper0(self) -> str:
        return str(self.arg0) + str(self.v0)
    @rx.var
    def c0_0(self) -> int:
        return self.v0 + 0
    @rx.var
    def c0_1(self) -> list[int]:
        return [x * 1 for x in self.items0 if x > self.v0 % 3]
    @rx.var
    async def c0_2(self) -> str:
        o = await self.get_state(S1)
        return o._helper1() + str(self.v0)
    @rx.var
    def c0_3(self) -> str:
        return self._helper0() + str(self.c0_0)
    @rx.var
    def c0_4(self) -> int:
        return self.v0 + 4
    @rx.var
    def c0_5(self) -> list[int]:
        return [x * 5 for x in self.items0 if x > self.v0 % 3]
    @rx.var
    async def c0_6(self) -> str:
        o = await self.get_state(S1)
        return o._helper1() + str(self.v0)
    @rx.var
    def c0_7(self) -> str:
        return self._helper0() + str(self.c0_0)

class S1(rx.State):
    v1: int = 1
    items1: list[int] = [1, 2, 3]
    def _helper1(self) -> str:
        return str(self.arg1) + str(self.v1)
    @rx.var
    def c1_0(self) -> int:
        return self.v1 + 0
    @rx.var
    def c1_1(self) -> list[int]:
        return [x * 1 for x in self.items1 if x > self.v1 % 3]
    @rx.var
    async def c1_2(self) -> str:
        o = await self.get_state(S2)
        return o._helper2() + str(self.v1)
    @rx.var
    def c1_3(self) -> str:
        return self._helper1() + str(self.c1_0)
    @rx.var
    def c1_4(self) -> int:
        return self.v1 + 4
    @rx.var
    def c1_5(self) -> list[int]:
        return [x * 5 for x in self.items1 if x > self.v1 % 3]
    @rx.var
    async def c1_6(self) -> str:
        o = await self.get_state(S2)
        return o._helper2() + str(self.v1)
    @rx.var
    def c1_7(self) -> str:
        return self._helper1() + str(self.c1_0)

class S2(rx.State):
    v2: int = 2
    items2: list[int] = [1, 2, 3]
    def _helper2(self) -> str:
        return str(self.arg2) + str(self.v2)
    @rx.var
    def c2_0(self) -> int:
        return self.v2 + 0
    @rx.var
    def c2_1(self) -> list[int]:
        return [x * 1 for x in self.items2 if x > self.v2 % 3]
    @rx.var
    async def c2_2(self) -> str:
        o = await self.get_state(S3)
        return o._helper3() + str(self.v2)
    @rx.var
    def c2_3(self) -> str:
        return self._helper2() + str(self.c2_0)
    @rx.var
    def c2_4(self) -> int:
        return self.v2 + 4
    @rx.var
    def c2_5(self) -> list[int]:
        return [x * 5 for x in self.items2 if x > self.v2 % 3]
    @rx.var
    async def c2_6(self) -> str:
        o = await self.get_state(S3)
        return o._helper3() + str(self.v2)
    @rx.var
    def c2_7(self) -> str:
        return self._helper2() + str(self.c2_0)

class S3(rx.State):
    v3: int = 3
    items3: list[int] = [1, 2, 3]
    def _helper3(self) -> str:
        return str(self.arg3) + str(self.v3)
    @rx.var
    def c3_0(self) -> int:
        return self.v3 + 0
    @rx.var
    def c3_1(self) -> list[int]:
        return [x * 1 for x in self.items3 if x > self.v3 % 3]
    @rx.var
    async def c3_2(self) -> str:
        o = await self.get_state(S4)
        return o._helper4() + str(self.v3)
    @rx.var
    def c3_3(self) -> str:
        return self._helper3() + str(self.c3_0)
    @rx.var
    def c3_4(self) -> int:
        return self.v3 + 4
    @rx.var
    def c3_5(self) -> list[int]:
        return [x * 5 for x in self.items3 if x > self.v3 % 3]
    @rx.var
    async def c3_6(self) -> str:
        o = await self.get_state(S4)
        return o._helper4() + str(self.v3)
    @rx.var
    def c3_7(self) -> str:
        return self._helper3() + str(self.c3_0)

class S4(rx.State):
    v4: int = 4
    items4: list[int] = [1, 2, 3]
    def _helper4(self) -> str:
        return str(self.arg4) + str(self.v4)
    @rx.var
    def c4_0(self) -> int:
        return self.v4 + 0
    @rx.var
    def c4_1(self) -> list[int]:
        return [x * 1 for x in self.items4 if x > self.v4 % 3]
    @rx.var
    async def c4_2(self) -> str:
        o = await self.get_state(S5)
        return o._helper5() + str(self.v4)
    @rx.var
    def c4_3(self) -> str:
        return self._helper4() + str(self.c4_0)
    @rx.var
    def c4_4(self) -> int:
        return self.v4 + 4
    @rx.var
    def c4_5(self) -> list[int]:
        return [x * 5 for x in self.items4 if x > self.v4 % 3]
    @rx.var
    async def c4_6(self) -> str:
        o = await self.get_state(S5)
        return o._helper5() + str(self.v4)
    @rx.var
    def c4_7(self) -> str:
        return self._helper4() + str(self.c4_0)

class S5(rx.State):
    v5: int = 5
    items5: list[int] = [1, 2, 3]
    def _helper5(self) -> str:
        return str(self.arg5) + str(self.v5)
    @rx.var
    def c5_0(self) -> int:
        return self.v5 + 0
    @rx.var
    def c5_1(self) -> list[int]:
        return [x * 1 for x in self.items5 if x > self.v5 % 3]
    @rx.var
    async def c5_2(self) -> str:
        o = await self.get_state(S6)
        return o._helper6() + str(self.v5)
    @rx.var
    def c5_3(self) -> str:
        return self._helper5() + str(self.c5_0)
    @rx.var
    def c5_4(self) -> int:
        return self.v5 + 4
    @rx.var
    def c5_5(self) -> list[int]:
        return [x * 5 for x in self.items5 if x > self.v5 % 3]
    @rx.var
    async def c5_6(self) -> str:
        o = await self.get_state(S6)
        return o._helper6() + str(self.v5)
    @rx.var
    def c5_7(self) -> str:
        return self._helper5() + str(self.c5_0)

class S6(rx.State):
    v6: int = 6
    items6: list[int] = [1, 2, 3]
    def _helper6(self) -> str:
        return str(self.arg6) + str(self.v6)
    @rx.var
    def c6_0(self) -> int:
        return self.v6 + 0
    @rx.var
    def c6_1(self) -> list[int]:
        return [x * 1 for x in self.items6 if x > self.v6 % 3]
    @rx.var
    async def c6_2(self) -> str:
        o = await self.get_state(S7)
        return o._helper7() + str(self.v6)
    @rx.var
    def c6_3(self) -> str:
        return self._helper6() + str(self.c6_0)
    @rx.var
    def c6_4(self) -> int:
        return self.v6 + 4
    @rx.var
    def c6_5(self) -> list[int]:
        return [x * 5 for x in self.items6 if x > self.v6 % 3]
    @rx.var
    async def c6_6(self) -> str:
        o = await self.get_state(S7)
        return o._helper7() + str(self.v6)
    @rx.var
    def c6_7(self) -> str:
        return self._helper6() + str(self.c6_0)

class S7(rx.State):
    v7: int = 7
    items7: list[int] = [1, 2, 3]
    def _helper7(self) -> str:
        return str(self.arg7) + str(self.v7)
    @rx.var
    def c7_0(self) -> int:
        return self.v7 + 0
    @rx.var
    def c7_1(self) -> list[int]:
        return [x * 1 for x in self.items7 if x > self.v7 % 3]
    @rx.var
    async def c7_2(self) -> str:
        o = await self.get_state(S8)
        return o._helper8() + str(self.v7)
    @rx.var
    def c7_3(self) -> str:
        return self._helper7() + str(self.c7_0)
    @rx.var
    def c7_4(self) -> int:
        return self.v7 + 4
    @rx.var
    def c7_5(self) -> list[int]:
        return [x * 5 for x in self.items7 if x > self.v7 % 3]
    @rx.var
    async def c7_6(self) -> str:
        o = await self.get_state(S8)
        return o._helper8() + str(self.v7)
    @rx.var
    def c7_7(self) -> str:
        return self._helper7() + str(self.c7_0)

class S8(rx.State):
    v8: int = 8
    items8: list[int] = [1, 2, 3]
    def _helper8(self) -> str:
        return str(self.arg8) + str(self.v8)
    @rx.var
    def c8_0(self) -> int:
        return self.v8 + 0
    @rx.var
    def c8_1(self) -> list[int]:
        return [x * 1 for x in self.items8 if x > self.v8 % 3]
    @rx.var
    async def c8_2(self) -> str:
        o = await self.get_state(S9)
        return o._helper9() + str(self.v8)
    @rx.var
    def c8_3(self) -> str:
        return self._helper8() + str(self.c8_0)
    @rx.var
    def c8_4(self) -> int:
        return self.v8 + 4
    @rx.var
    def c8_5(self) -> list[int]:
        return [x * 5 for x in self.items8 if x > self.v8 % 3]
    @rx.var
    async def c8_6(self) -> str:
        o = await self.get_state(S9)
        return o._helper9() + str(self.v8)
    @rx.var
    def c8_7(self) -> str:
        return self._helper8() + str(self.c8_0)

class S9(rx.State):
    v9: int = 9
    items9: list[int] = [1, 2, 3]
    def _helper9(self) -> str:
        return str(self.arg9) + str(self.v9)
    @rx.var
    def c9_0(self) -> int:
        return self.v9 + 0
    @rx.var
    def c9_1(self) -> list[int]:
        return [x * 1 for x in self.items9 if x > self.v9 % 3]
    @rx.var
    async def c9_2(self) -> str:
        o = await self.get_state(S10)
        return o._helper10() + str(self.v9)
    @rx.var
    def c9_3(self) -> str:
        return self._helper9() + str(self.c9_0)
    @rx.var
    def c9_4(self) -> int:
        return self.v9 + 4
    @rx.var
    def c9_5(self) -> list[int]:
        return [x * 5 for x in self.items9 if x > self.v9 % 3]
    @rx.var
    async def c9_6(self) -> str:
        o = await self.get_state(S10)
        return o._helper10() + str(self.v9)
    @rx.var
    def c9_7(self) -> str:
        return self._helper9() + str(self.c9_0)

class S10(rx.State):
    v10: int = 10
    items10: list[int] = [1, 2, 3]
    def _helper10(self) -> str:
        return str(self.arg10) + str(self.v10)
    @rx.var
    def c10_0(self) -> int:
        return self.v10 + 0
    @rx.var
    def c10_1(self) -> list[int]:
        return [x * 1 for x in self.items10 if x > self.v10 % 3]
    @rx.var
    async def c10_2(self) -> str:
        o = await self.get_state(S11)
        return o._helper11() + str(self.v10)
    @rx.var
    def c10_3(self) -> str:
        return self._helper10() + str(self.c10_0)
    @rx.var
    def c10_4(self) -> int:
        return self.v10 + 4
    @rx.var
    def c10_5(self) -> list[int]:
        return [x * 5 for x in self.items10 if x > self.v10 % 3]
    @rx.var
    async def c10_6(self) -> str:
        o = await self.get_state(S11)
        return o._helper11() + str(self.v10)
    @rx.var
    def c10_7(self) -> str:
        return self._helper10() + str(self.c10_0)

class S11(rx.State):
    v11: int = 11
    items11: list[int] = [1, 2, 3]
    def _helper11(self) -> str:
        return str(self.arg11) + str(self.v11)
    @rx.var
    def c11_0(self) -> int:
        return self.v11 + 0
    @rx.var
    def c11_1(self) -> list[int]:
        return [x * 1 for x in self.items11 if x > self.v11 % 3]
    @rx.var
    async def c11_2(self) -> str:
        o = await self.get_state(S12)
        return o._helper12() + str(self.v11)
    @rx.var
    def c11_3(self) -> str:
        return self._helper11() + str(self.c11_0)
    @rx.var
    def c11_4(self) -> int:
        return self.v11 + 4
    @rx.var
    def c11_5(self) -> list[int]:
        return [x * 5 for x in self.items11 if x > self.v11 % 3]
    @rx.var
    async def c11_6(self) -> str:
        o = await self.get_state(S12)
        return o._helper12() + str(self.v11)
    @rx.var
    def c11_7(self) -> str:
        return self._helper11() + str(self.c11_0)

class S12(rx.State):
    v12: int = 12
    items12: list[int] = [1, 2, 3]
    def _helper12(self) -> str:
        return str(self.arg12) + str(self.v12)
    @rx.var
    def c12_0(self) -> int:
        return self.v12 + 0
    @rx.var
    def c12_1(self) -> list[int]:
        return [x * 1 for x in self.items12 if x > self.v12 % 3]
    @rx.var
    async def c12_2(self) -> str:
        o = await self.get_state(S13)
        return o._helper13() + str(self.v12)
    @rx.var
    def c12_3(self) -> str:
        return self._helper12() + str(self.c12_0)
    @rx.var
    def c12_4(self) -> int:
        return self.v12 + 4
    @rx.var
    def c12_5(self) -> list[int]:
        return [x * 5 for x in self.items12 if x > self.v12 % 3]
    @rx.var
    async def c12_6(self) -> str:
        o = await self.get_state(S13)
        return o._helper13() + str(self.v12)
    @rx.var
    def c12_7(self) -> str:
        return self._helper12() + str(self.c12_0)

class S13(rx.State):
    v13: int = 13
    items13: list[int] = [1, 2, 3]
    def _helper13(self) -> str:
        return str(self.arg13) + str(self.v13)
    @rx.var
    def c13_0(self) -> int:
        return self.v13 + 0
    @rx.var
    def c13_1(self) -> list[int]:
        return [x * 1 for x in self.items13 if x > self.v13 % 3]
    @rx.var
    async def c13_2(self) -> str:
        o = await self.get_state(S14)
        return o._helper14() + str(self.v13)
    @rx.var
    def c13_3(self) -> str:
        return self._helper13() + str(self.c13_0)
    @rx.var
    def c13_4(self) -> int:
        return self.v13 + 4
    @rx.var
    def c13_5(self) -> list[int]:
        return [x * 5 for x in self.items13 if x > self.v13 % 3]
    @rx.var
    async def c13_6(self) -> str:
        o = await self.get_state(S14)
        return o._helper14() + str(self.v13)
    @rx.var
    def c13_7(self) -> str:
        return self._helper13() + str(self.c13_0)

class S14(rx.State):
    v14: int = 14
    items14: list[int] = [1, 2, 3]
    def _helper14(self) -> str:
        return str(self.arg14) + str(self.v14)
    @rx.var
    def c14_0(self) -> int:
        return self.v14 + 0
    @rx.var
    def c14_1(self) -> list[int]:
        return [x * 1 for x in self.items14 if x > self.v14 % 3]
    @rx.var
    async def c14_2(self) -> str:
        o = await self.get_state(S15)
        return o._helper15() + str(self.v14)
    @rx.var
    def c14_3(self) -> str:
        return self._helper14() + str(self.c14_0)
    @rx.var
    def c14_4(self) -> int:
        return self.v14 + 4
    @rx.var
    def c14_5(self) -> list[int]:
        return [x * 5 for x in self.items14 if x > self.v14 % 3]
    @rx.var
    async def c14_6(self) -> str:
        o = await self.get_state(S15)
        return o._helper15() + str(self.v14)
    @rx.var
    def c14_7(self) -> str:
        return self._helper14() + str(self.c14_0)

class S15(rx.State):
    v15: int = 15
    items15: list[int] = [1, 2, 3]
    def _helper15(self) -> str:
        return str(self.arg15) + str(self.v15)
    @rx.var
    def c15_0(self) -> int:
        return self.v15 + 0
    @rx.var
    def c15_1(self) -> list[int]:
        return [x * 1 for x in self.items15 if x > self.v15 % 3]
    @rx.var
    async def c15_2(self) -> str:
        o = await self.get_state(S16)
        return o._helper16() + str(self.v15)
    @rx.var
    def c15_3(self) -> str:
        return self._helper15() + str(self.c15_0)
    @rx.var
    def c15_4(self) -> int:
        return self.v15 + 4
    @rx.var
    def c15_5(self) -> list[int]:
        return [x * 5 for x in self.items15 if x > self.v15 % 3]
    @rx.var
    async def c15_6(self) -> str:
        o = await self.get_state(S16)
        return o._helper16() + str(self.v15)
    @rx.var
    def c15_7(self) -> str:
        return self._helper15() + str(self.c15_0)

class S16(rx.State):
    v16: int = 16
    items16: list[int] = [1, 2, 3]
    def _helper16(self) -> str:
        return str(self.arg16) + str(self.v16)
    @rx.var
    def c16_0(self) -> int:
        return self.v16 + 0
    @rx.var
    def c16_1(self) -> list[int]:
        return [x * 1 for x in self.items16 if x > self.v16 % 3]
    @rx.var
    async def c16_2(self) -> str:
        o = await self.get_state(S17)
        return o._helper17() + str(self.v16)
    @rx.var
    def c16_3(self) -> str:
        return self._helper16() + str(self.c16_0)
    @rx.var
    def c16_4(self) -> int:
        return self.v16 + 4
    @rx.var
    def c16_5(self) -> list[int]:
        return [x * 5 for x in self.items16 if x > self.v16 % 3]
    @rx.var
    async def c16_6(self) -> str:
        o = await self.get_state(S17)
        return o._helper17() + str(self.v16)
    @rx.var
    def c16_7(self) -> str:
        return self._helper16() + str(self.c16_0)

class S17(rx.State):
    v17: int = 17
    items17: list[int] = [1, 2, 3]
    def _helper17(self) -> str:
        return str(self.arg17) + str(self.v17)
    @rx.var
    def c17_0(self) -> int:
        return self.v17 + 0
    @rx.var
    def c17_1(self) -> list[int]:
        return [x * 1 for x in self.items17 if x > self.v17 % 3]
    @rx.var
    async def c17_2(self) -> str:
        o = await self.get_state(S18)
        return o._helper18() + str(self.v17)
    @rx.var
    def c17_3(self) -> str:
        return self._helper17() + str(self.c17_0)
    @rx.var
    def c17_4(self) -> int:
        return self.v17 + 4
    @rx.var
    def c17_5(self) -> list[int]:
        return [x * 5 for x in self.items17 if x > self.v17 % 3]
    @rx.var
    async def c17_6(self) -> str:
        o = await self.get_state(S18)
        return o._helper18() + str(self.v17)
    @rx.var
    def c17_7(self) -> str:
        return self._helper17() + str(self.c17_0)

class S18(rx.State):
    v18: int = 18
    items18: list[int] = [1, 2, 3]
    def _helper18(self) -> str:
        return str(self.arg18) + str(self.v18)
    @rx.var
    def c18_0(self) -> int:
        return self.v18 + 0
    @rx.var
    def c18_1(self) -> list[int]:
        return [x * 1 for x in self.items18 if x > self.v18 % 3]
    @rx.var
    async def c18_2(self) -> str:
        o = await self.get_state(S19)
        return o._helper19() + str(self.v18)
    @rx.var
    def c18_3(self) -> str:
        return self._helper18() + str(self.c18_0)
    @rx.var
    def c18_4(self) -> int:
        return self.v18 + 4
    @rx.var
    def c18_5(self) -> list[int]:
        return [x * 5 for x in self.items18 if x > self.v18 % 3]
    @rx.var
    async def c18_6(self) -> str:
        o = await self.get_state(S19)
        return o._helper19() + str(self.v18)
    @rx.var
    def c18_7(self) -> str:
        return self._helper18() + str(self.c18_0)

class S19(rx.State):
    v19: int = 19
    items19: list[int] = [1, 2, 3]
    def _helper19(self) -> str:
        return str(self.arg19) + str(self.v19)
    @rx.var
    def c19_0(self) -> int:
        return self.v19 + 0
    @rx.var
    def c19_1(self) -> list[int]:
        return [x * 1 for x in self.items19 if x > self.v19 % 3]
    @rx.var
    async def c19_2(self) -> str:
        o = await self.get_state(S20)
        return o._helper20() + str(self.v19)
    @rx.var
    def c19_3(self) -> str:
        return self._helper19() + str(self.c19_0)
    @rx.var
    def c19_4(self) -> int:
        return self.v19 + 4
    @rx.var
    def c19_5(self) -> list[int]:
        return [x * 5 for x in self.items19 if x > self.v19 % 3]
    @rx.var
    async def c19_6(self) -> str:
        o = await self.get_state(S20)
        return o._helper20() + str(self.v19)
    @rx.var
    def c19_7(self) -> str:
        return self._helper19() + str(self.c19_0)

class S20(rx.State):
    v20: int = 20
    items20: list[int] = [1, 2, 3]
    def _helper20(self) -> str:
        return str(self.arg20) + str(self.v20)
    @rx.var
    def c20_0(self) -> int:
        return self.v20 + 0
    @rx.var
    def c20_1(self) -> list[int]:
        return [x * 1 for x in self.items20 if x > self.v20 % 3]
    @rx.var
    async def c20_2(self) -> str:
        o = await self.get_state(S21)
        return o._helper21() + str(self.v20)
    @rx.var
    def c20_3(self) -> str:
        return self._helper20() + str(self.c20_0)
    @rx.var
    def c20_4(self) -> int:
        return self.v20 + 4
    @rx.var
    def c20_5(self) -> list[int]:
        return [x * 5 for x in self.items20 if x > self.v20 % 3]
    @rx.var
    async def c20_6(self) -> str:
        o = await self.get_state(S21)
        return o._helper21() + str(self.v20)
    @rx.var
    def c20_7(self) -> str:
        return self._helper20() + str(self.c20_0)

class S21(rx.State):
    v21: int = 21
    items21: list[int] = [1, 2, 3]
    def _helper21(self) -> str:
        return str(self.arg21) + str(self.v21)
    @rx.var
    def c21_0(self) -> int:
        return self.v21 + 0
    @rx.var
    def c21_1(self) -> list[int]:
        return [x * 1 for x in self.items21 if x > self.v21 % 3]
    @rx.var
    async def c21_2(self) -> str:
        o = await self.get_state(S22)
        return o._helper22() + str(self.v21)
    @rx.var
    def c21_3(self) -> str:
        return self._helper21() + str(self.c21_0)
    @rx.var
    def c21_4(self) -> int:
        return self.v21 + 4
    @rx.var
    def c21_5(self) -> list[int]:
        return [x * 5 for x in self.items21 if x > self.v21 % 3]
    @rx.var
    async def c21_6(self) -> str:
        o = await self.get_state(S22)
        return o._helper22() + str(self.v21)
    @rx.var
    def c21_7(self) -> str:
        return self._helper21() + str(self.c21_0)

class S22(rx.State):
    v22: int = 22
    items22: list[int] = [1, 2, 3]
    def _helper22(self) -> str:
        return str(self.arg22) + str(self.v22)
    @rx.var
    def c22_0(self) -> int:
        return self.v22 + 0
    @rx.var
    def c22_1(self) -> list[int]:
        return [x * 1 for x in self.items22 if x > self.v22 % 3]
    @rx.var
    async def c22_2(self) -> str:
        o = await self.get_state(S23)
        return o._helper23() + str(self.v22)
    @rx.var
    def c22_3(self) -> str:
        return self._helper22() + str(self.c22_0)
    @rx.var
    def c22_4(self) -> int:
        return self.v22 + 4
    @rx.var
    def c22_5(self) -> list[int]:
        return [x * 5 for x in self.items22 if x > self.v22 % 3]
    @rx.var
    async def c22_6(self) -> str:
        o = await self.get_state(S23)
        return o._helper23() + str(self.v22)
    @rx.var
    def c22_7(self) -> str:
        return self._helper22() + str(self.c22_0)

class S23(rx.State):
    v23: int = 23
    items23: list[int] = [1, 2, 3]
    def _helper23(self) -> str:
        return str(self.arg23) + str(self.v23)
    @rx.var
    def c23_0(self) -> int:
        return self.v23 + 0
    @rx.var
    def c23_1(self) -> list[int]:
        return [x * 1 for x in self.items23 if x > self.v23 % 3]
    @rx.var
    async def c23_2(self) -> str:
        o = await self.get_state(S24)
        return o._helper24() + str(self.v23)
    @rx.var
    def c23_3(self) -> str:
        return self._helper23() + str(self.c23_0)
    @rx.var
    def c23_4(self) -> int:
        return self.v23 + 4
    @rx.var
    def c23_5(self) -> list[int]:
        return [x * 5 for x in self.items23 if x > self.v23 % 3]
    @rx.var
    async def c23_6(self) -> str:
        o = await self.get_state(S24)
        return o._helper24() + str(self.v23)
    @rx.var
    def c23_7(self) -> str:
        return self._helper23() + str(self.c23_0)

class S24(rx.State):
    v24: int = 24
    items24: list[int] = [1, 2, 3]
    def _helper24(self) -> str:
        return str(self.arg24) + str(self.v24)
    @rx.var
    def c24_0(self) -> int:
        return self.v24 + 0
    @rx.var
    def c24_1(self) -> list[int]:
        return [x * 1 for x in self.items24 if x > self.v24 % 3]
    @rx.var
    async def c24_2(self) -> str:
        o = await self.get_state(S25)
        return o._helper25() + str(self.v24)
    @rx.var
    def c24_3(self) -> str:
        return self._helper24() + str(self.c24_0)
    @rx.var
    def c24_4(self) -> int:
        return self.v24 + 4
    @rx.var
    def c24_5(self) -> list[int]:
        return [x * 5 for x in self.items24 if x > self.v24 % 3]
    @rx.var
    async def c24_6(self) -> str:
        o = await self.get_state(S25)
        return o._helper25() + str(self.v24)
    @rx.var
    def c24_7(self) -> str:
        return self._helper24() + str(self.c24_0)

class S25(rx.State):
    v25: int = 25
    items25: list[int] = [1, 2, 3]
    def _helper25(self) -> str:
        return str(self.arg25) + str(self.v25)
    @rx.var
    def c25_0(self) -> int:
        return self.v25 + 0
    @rx.var
    def c25_1(self) -> list[int]:
        return [x * 1 for x in self.items25 if x > self.v25 % 3]
    @rx.var
    async def c25_2(self) -> str:
        o = await self.get_state(S26)
        return o._helper26() + str(self.v25)
    @rx.var
    def c25_3(self) -> str:
        return self._helper25() + str(self.c25_0)
    @rx.var
    def c25_4(self) -> int:
        return self.v25 + 4
    @rx.var
    def c25_5(self) -> list[int]:
        return [x * 5 for x in self.items25 if x > self.v25 % 3]
    @rx.var
    async def c25_6(self) -> str:
        o = await self.get_state(S26)
        return o._helper26() + str(self.v25)
    @rx.var
    def c25_7(self) -> str:
        return self._helper25() + str(self.c25_0)

class S26(rx.State):
    v26: int = 26
    items26: list[int] = [1, 2, 3]
    def _helper26(self) -> str:
        return str(self.arg26) + str(self.v26)
    @rx.var
    def c26_0(self) -> int:
        return self.v26 + 0
    @rx.var
    def c26_1(self) -> list[int]:
        return [x * 1 for x in self.items26 if x > self.v26 % 3]
    @rx.var
    async def c26_2(self) -> str:
        o = await self.get_state(S27)
        return o._helper27() + str(self.v26)
    @rx.var
    def c26_3(self) -> str:
        return self._helper26() + str(self.c26_0)
    @rx.var
    def c26_4(self) -> int:
        return self.v26 + 4
    @rx.var
    def c26_5(self) -> list[int]:
        return [x * 5 for x in self.items26 if x > self.v26 % 3]
    @rx.var
    async def c26_6(self) -> str:
        o = await self.get_state(S27)
        return o._helper27() + str(self.v26)
    @rx.var
    def c26_7(self) -> str:
        return self._helper26() + str(self.c26_0)

class S27(rx.State):
    v27: int = 27
    items27: list[int] = [1, 2, 3]
    def _helper27(self) -> str:
        return str(self.arg27) + str(self.v27)
    @rx.var
    def c27_0(self) -> int:
        return self.v27 + 0
    @rx.var
    def c27_1(self) -> list[int]:
        return [x * 1 for x in self.items27 if x > self.v27 % 3]
    @rx.var
    async def c27_2(self) -> str:
        o = await self.get_state(S28)
        return o._helper28() + str(self.v27)
    @rx.var
    def c27_3(self) -> str:
        return self._helper27() + str(self.c27_0)
    @rx.var
    def c27_4(self) -> int:
        return self.v27 + 4
    @rx.var
    def c27_5(self) -> list[int]:
        return [x * 5 for x in self.items27 if x > self.v27 % 3]
    @rx.var
    async def c27_6(self) -> str:
        o = await self.get_state(S28)
        return o._helper28() + str(self.v27)
    @rx.var
    def c27_7(self) -> str:
        return self._helper27() + str(self.c27_0)

class S28(rx.State):
    v28: int = 28
    items28: list[int] = [1, 2, 3]
    def _helper28(self) -> str:
        return str(self.arg28) + str(self.v28)
    @rx.var
    def c28_0(self) -> int:
        return self.v28 + 0
    @rx.var
    def c28_1(self) -> list[int]:
        return [x * 1 for x in self.items28 if x > self.v28 % 3]
    @rx.var
    async def c28_2(self) -> str:
        o = await self.get_state(S29)
        return o._helper29() + str(self.v28)
    @rx.var
    def c28_3(self) -> str:
        return self._helper28() + str(self.c28_0)
    @rx.var
    def c28_4(self) -> int:
        return self.v28 + 4
    @rx.var
    def c28_5(self) -> list[int]:
        return [x * 5 for x in self.items28 if x > self.v28 % 3]
    @rx.var
    async def c28_6(self) -> str:
        o = await self.get_state(S29)
        return o._helper29() + str(self.v28)
    @rx.var
    def c28_7(self) -> str:
        return self._helper28() + str(self.c28_0)

class S29(rx.State):
    v29: int = 29
    items29: list[int] = [1, 2, 3]
    def _helper29(self) -> str:
        return str(self.arg29) + str(self.v29)
    @rx.var
    def c29_0(self) -> int:
        return self.v29 + 0
    @rx.var
    def c29_1(self) -> list[int]:
        return [x * 1 for x in self.items29 if x > self.v29 % 3]
    @rx.var
    async def c29_2(self) -> str:
        o = await self.get_state(S30)
        return o._helper30() + str(self.v29)
    @rx.var
    def c29_3(self) -> str:
        return self._helper29() + str(self.c29_0)
    @rx.var
    def c29_4(self) -> int:
        return self.v29 + 4
    @rx.var
    def c29_5(self) -> list[int]:
        return [x * 5 for x in self.items29 if x > self.v29 % 3]
    @rx.var
    async def c29_6(self) -> str:
        o = await self.get_state(S30)
        return o._helper30() + str(self.v29)
    @rx.var
    def c29_7(self) -> str:
        return self._helper29() + str(self.c29_0)

class S30(rx.State):
    v30: int = 30
    items30: list[int] = [1, 2, 3]
    def _helper30(self) -> str:
        return str(self.arg30) + str(self.v30)
    @rx.var
    def c30_0(self) -> int:
        return self.v30 + 0
    @rx.var
    def c30_1(self) -> list[int]:
        return [x * 1 for x in self.items30 if x > self.v30 % 3]
    @rx.var
    async def c30_2(self) -> str:
        o = await self.get_state(S31)
        return o._helper31() + str(self.v30)
    @rx.var
    def c30_3(self) -> str:
        return self._helper30() + str(self.c30_0)
    @rx.var
    def c30_4(self) -> int:
        return self.v30 + 4
    @rx.var
    def c30_5(self) -> list[int]:
        return [x * 5 for x in self.items30 if x > self.v30 % 3]
    @rx.var
    async def c30_6(self) -> str:
        o = await self.get_state(S31)
        return o._helper31() + str(self.v30)
    @rx.var
    def c30_7(self) -> str:
        return self._helper30() + str(self.c30_0)

class S31(rx.State):
    v31: int = 31
    items31: list[int] = [1, 2, 3]
    def _helper31(self) -> str:
        return str(self.arg31) + str(self.v31)
    @rx.var
    def c31_0(self) -> int:
        return self.v31 + 0
    @rx.var
    def c31_1(self) -> list[int]:
        return [x * 1 for x in self.items31 if x > self.v31 % 3]
    @rx.var
    async def c31_2(self) -> str:
        o = await self.get_state(S32)
        return o._helper32() + str(self.v31)
    @rx.var
    def c31_3(self) -> str:
        return self._helper31() + str(self.c31_0)
    @rx.var
    def c31_4(self) -> int:
        return self.v31 + 4
    @rx.var
    def c31_5(self) -> list[int]:
        return [x * 5 for x in self.items31 if x > self.v31 % 3]
    @rx.var
    async def c31_6(self) -> str:
        o = await self.get_state(S32)
        return o._helper32() + str(self.v31)
    @rx.var
    def c31_7(self) -> str:
        return self._helper31() + str(self.c31_0)

class S32(rx.State):
    v32: int = 32
    items32: list[int] = [1, 2, 3]
    def _helper32(self) -> str:
        return str(self.arg32) + str(self.v32)
    @rx.var
    def c32_0(self) -> int:
        return self.v32 + 0
    @rx.var
    def c32_1(self) -> list[int]:
        return [x * 1 for x in self.items32 if x > self.v32 % 3]
    @rx.var
    async def c32_2(self) -> str:
        o = await self.get_state(S33)
        return o._helper33() + str(self.v32)
    @rx.var
    def c32_3(self) -> str:
        return self._helper32() + str(self.c32_0)
    @rx.var
    def c32_4(self) -> int:
        return self.v32 + 4
    @rx.var
    def c32_5(self) -> list[int]:
        return [x * 5 for x in self.items32 if x > self.v32 % 3]
    @rx.var
    async def c32_6(self) -> str:
        o = await self.get_state(S33)
        return o._helper33() + str(self.v32)
    @rx.var
    def c32_7(self) -> str:
        return self._helper32() + str(self.c32_0)

class S33(rx.State):
    v33: int = 33
    items33: list[int] = [1, 2, 3]
    def _helper33(self) -> str:
        return str(self.arg33) + str(self.v33)
    @rx.var
    def c33_0(self) -> int:
        return self.v33 + 0
    @rx.var
    def c33_1(self) -> list[int]:
        return [x * 1 for x in self.items33 if x > self.v33 % 3]
    @rx.var
    async def c33_2(self) -> str:
        o = await self.get_state(S34)
        return o._helper34() + str(self.v33)
    @rx.var
    def c33_3(self) -> str:
        return self._helper33() + str(self.c33_0)
    @rx.var
    def c33_4(self) -> int:
        return self.v33 + 4
    @rx.var
    def c33_5(self) -> list[int]:
        return [x * 5 for x in self.items33 if x > self.v33 % 3]
    @rx.var
    async def c33_6(self) -> str:
        o = await self.get_state(S34)
        return o._helper34() + str(self.v33)
    @rx.var
    def c33_7(self) -> str:
        return self._helper33() + str(self.c33_0)

class S34(rx.State):
    v34: int = 34
    items34: list[int] = [1, 2, 3]
    def _helper34(self) -> str:
        return str(self.arg34) + str(self.v34)
    @rx.var
    def c34_0(self) -> int:
        return self.v34 + 0
    @rx.var
    def c34_1(self) -> list[int]:
        return [x * 1 for x in self.items34 if x > self.v34 % 3]
    @rx.var
    async def c34_2(self) -> str:
        o = await self.get_state(S35)
        return o._helper35() + str(self.v34)
    @rx.var
    def c34_3(self) -> str:
        return self._helper34() + str(self.c34_0)
    @rx.var
    def c34_4(self) -> int:
        return self.v34 + 4
    @rx.var
    def c34_5(self) -> list[int]:
        return [x * 5 for x in self.items34 if x > self.v34 % 3]
    @rx.var
    async def c34_6(self) -> str:
        o = await self.get_state(S35)
        return o._helper35() + str(self.v34)
    @rx.var
    def c34_7(self) -> str:
        return self._helper34() + str(self.c34_0)

class S35(rx.State):
    v35: int = 35
    items35: list[int] = [1, 2, 3]
    def _helper35(self) -> str:
        return str(self.arg35) + str(self.v35)
    @rx.var
    def c35_0(self) -> int:
        return self.v35 + 0
    @rx.var
    def c35_1(self) -> list[int]:
        return [x * 1 for x in self.items35 if x > self.v35 % 3]
    @rx.var
    async def c35_2(self) -> str:
        o = await self.get_state(S36)
        return o._helper36() + str(self.v35)
    @rx.var
    def c35_3(self) -> str:
        return self._helper35() + str(self.c35_0)
    @rx.var
    def c35_4(self) -> int:
        return self.v35 + 4
    @rx.var
    def c35_5(self) -> list[int]:
        return [x * 5 for x in self.items35 if x > self.v35 % 3]
    @rx.var
    async def c35_6(self) -> str:
        o = await self.get_state(S36)
        return o._helper36() + str(self.v35)
    @rx.var
    def c35_7(self) -> str:
        return self._helper35() + str(self.c35_0)

class S36(rx.State):
    v36: int = 36
    items36: list[int] = [1, 2, 3]
    def _helper36(self) -> str:
        return str(self.arg36) + str(self.v36)
    @rx.var
    def c36_0(self) -> int:
        return self.v36 + 0
    @rx.var
    def c36_1(self) -> list[int]:
        return [x * 1 for x in self.items36 if x > self.v36 % 3]
    @rx.var
    async def c36_2(self) -> str:
        o = await self.get_state(S37)
        return o._helper37() + str(self.v36)
    @rx.var
    def c36_3(self) -> str:
        return self._helper36() + str(self.c36_0)
    @rx.var
    def c36_4(self) -> int:
        return self.v36 + 4
    @rx.var
    def c36_5(self) -> list[int]:
        return [x * 5 for x in self.items36 if x > self.v36 % 3]
    @rx.var
    async def c36_6(self) -> str:
        o = await self.get_state(S37)
        return o._helper37() + str(self.v36)
    @rx.var
    def c36_7(self) -> str:
        return self._helper36() + str(self.c36_0)

class S37(rx.State):
    v37: int = 37
    items37: list[int] = [1, 2, 3]
    def _helper37(self) -> str:
        return str(self.arg37) + str(self.v37)
    @rx.var
    def c37_0(self) -> int:
        return self.v37 + 0
    @rx.var
    def c37_1(self) -> list[int]:
        return [x * 1 for x in self.items37 if x > self.v37 % 3]
    @rx.var
    async def c37_2(self) -> str:
        o = await self.get_state(S38)
        return o._helper38() + str(self.v37)
    @rx.var
    def c37_3(self) -> str:
        return self._helper37() + str(self.c37_0)
    @rx.var
    def c37_4(self) -> int:
        return self.v37 + 4
    @rx.var
    def c37_5(self) -> list[int]:
        return [x * 5 for x in self.items37 if x > self.v37 % 3]
    @rx.var
    async def c37_6(self) -> str:
        o = await self.get_state(S38)
        return o._helper38() + str(self.v37)
    @rx.var
    def c37_7(self) -> str:
        return self._helper37() + str(self.c37_0)

class S38(rx.State):
    v38: int = 38
    items38: list[int] = [1, 2, 3]
    def _helper38(self) -> str:
        return str(self.arg38) + str(self.v38)
    @rx.var
    def c38_0(self) -> int:
        return self.v38 + 0
    @rx.var
    def c38_1(self) -> list[int]:
        return [x * 1 for x in self.items38 if x > self.v38 % 3]
    @rx.var
    async def c38_2(self) -> str:
        o = await self.get_state(S39)
        return o._helper39() + str(self.v38)
    @rx.var
    def c38_3(self) -> str:
        return self._helper38() + str(self.c38_0)
    @rx.var
    def c38_4(self) -> int:
        return self.v38 + 4
    @rx.var
    def c38_5(self) -> list[int]:
        return [x * 5 for x in self.items38 if x > self.v38 % 3]
    @rx.var
    async def c38_6(self) -> str:
        o = await self.get_state(S39)
        return o._helper39() + str(self.v38)
    @rx.var
    def c38_7(self) -> str:
        return self._helper38() + str(self.c38_0)

class S39(rx.State):
    v39: int = 39
    items39: list[int] = [1, 2, 3]
    def _helper39(self) -> str:
        return str(self.arg39) + str(self.v39)
    @rx.var
    def c39_0(self) -> int:
        return self.v39 + 0
    @rx.var
    def c39_1(self) -> list[int]:
        return [x * 1 for x in self.items39 if x > self.v39 % 3]
    @rx.var
    async def c39_2(self) -> str:
        o = await self.get_state(S40)
        return o._helper40() + str(self.v39)
    @rx.var
    def c39_3(self) -> str:
        return self._helper39() + str(self.c39_0)
    @rx.var
    def c39_4(self) -> int:
        return self.v39 + 4
    @rx.var
    def c39_5(self) -> list[int]:
        return [x * 5 for x in self.items39 if x > self.v39 % 3]
    @rx.var
    async def c39_6(self) -> str:
        o = await self.get_state(S40)
        return o._helper40() + str(self.v39)
    @rx.var
    def c39_7(self) -> str:
        return self._helper39() + str(self.c39_0)

class S40(rx.State):
    v40: int = 40
    items40: list[int] = [1, 2, 3]
    def _helper40(self) -> str:
        return str(self.arg40) + str(self.v40)
    @rx.var
    def c40_0(self) -> int:
        return self.v40 + 0
    @rx.var
    def c40_1(self) -> list[int]:
        return [x * 1 for x in self.items40 if x > self.v40 % 3]
    @rx.var
    async def c40_2(self) -> str:
        o = await self.get_state(S41)
        return o._helper41() + str(self.v40)
    @rx.var
    def c40_3(self) -> str:
        return self._helper40() + str(self.c40_0)
    @rx.var
    def c40_4(self) -> int:
        return self.v40 + 4
    @rx.var
    def c40_5(self) -> list[int]:
        return [x * 5 for x in self.items40 if x > self.v40 % 3]
    @rx.var
    async def c40_6(self) -> str:
        o = await self.get_state(S41)
        return o._helper41() + str(self.v40)
    @rx.var
    def c40_7(self) -> str:
        return self._helper40() + str(self.c40_0)

class S41(rx.State):
    v41: int = 41
    items41: list[int] = [1, 2, 3]
    def _helper41(self) -> str:
        return str(self.arg41) + str(self.v41)
    @rx.var
    def c41_0(self) -> int:
        return self.v41 + 0
    @rx.var
    def c41_1(self) -> list[int]:
        return [x * 1 for x in self.items41 if x > self.v41 % 3]
    @rx.var
    async def c41_2(self) -> str:
        o = await self.get_state(S42)
        return o._helper42() + str(self.v41)
    @rx.var
    def c41_3(self) -> str:
        return self._helper41() + str(self.c41_0)
    @rx.var
    def c41_4(self) -> int:
        return self.v41 + 4
    @rx.var
    def c41_5(self) -> list[int]:
        return [x * 5 for x in self.items41 if x > self.v41 % 3]
    @rx.var
    async def c41_6(self) -> str:
        o = await self.get_state(S42)
        return o._helper42() + str(self.v41)
    @rx.var
    def c41_7(self) -> str:
        return self._helper41() + str(self.c41_0)

class S42(rx.State):
    v42: int = 42
    items42: list[int] = [1, 2, 3]
    def _helper42(self) -> str:
        return str(self.arg42) + str(self.v42)
    @rx.var
    def c42_0(self) -> int:
        return self.v42 + 0
    @rx.var
    def c42_1(self) -> list[int]:
        return [x * 1 for x in self.items42 if x > self.v42 % 3]
    @rx.var
    async def c42_2(self) -> str:
        o = await self.get_state(S43)
        return o._helper43() + str(self.v42)
    @rx.var
    def c42_3(self) -> str:
        return self._helper42() + str(self.c42_0)
    @rx.var
    def c42_4(self) -> int:
        return self.v42 + 4
    @rx.var
    def c42_5(self) -> list[int]:
        return [x * 5 for x in self.items42 if x > self.v42 % 3]
    @rx.var
    async def c42_6(self) -> str:
        o = await self.get_state(S43)
        return o._helper43() + str(self.v42)
    @rx.var
    def c42_7(self) -> str:
        return self._helper42() + str(self.c42_0)

class S43(rx.State):
    v43: int = 43
    items43: list[int] = [1, 2, 3]
    def _helper43(self) -> str:
        return str(self.arg43) + str(self.v43)
    @rx.var
    def c43_0(self) -> int:
        return self.v43 + 0
    @rx.var
    def c43_1(self) -> list[int]:
        return [x * 1 for x in self.items43 if x > self.v43 % 3]
    @rx.var
    async def c43_2(self) -> str:
        o = await self.get_state(S44)
        return o._helper44() + str(self.v43)
    @rx.var
    def c43_3(self) -> str:
        return self._helper43() + str(self.c43_0)
    @rx.var
    def c43_4(self) -> int:
        return self.v43 + 4
    @rx.var
    def c43_5(self) -> list[int]:
        return [x * 5 for x in self.items43 if x > self.v43 % 3]
    @rx.var
    async def c43_6(self) -> str:
        o = await self.get_state(S44)
        return o._helper44() + str(self.v43)
    @rx.var
    def c43_7(self) -> str:
        return self._helper43() + str(self.c43_0)

class S44(rx.State):
    v44: int = 44
    items44: list[int] = [1, 2, 3]
    def _helper44(self) -> str:
        return str(self.arg44) + str(self.v44)
    @rx.var
    def c44_0(self) -> int:
        return self.v44 + 0
    @rx.var
    def c44_1(self) -> list[int]:
        return [x * 1 for x in self.items44 if x > self.v44 % 3]
    @rx.var
    async def c44_2(self) -> str:
        o = await self.get_state(S45)
        return o._helper45() + str(self.v44)
    @rx.var
    def c44_3(self) -> str:
        return self._helper44() + str(self.c44_0)
    @rx.var
    def c44_4(self) -> int:
        return self.v44 + 4
    @rx.var
    def c44_5(self) -> list[int]:
        return [x * 5 for x in self.items44 if x > self.v44 % 3]
    @rx.var
    async def c44_6(self) -> str:
        o = await self.get_state(S45)
        return o._helper45() + str(self.v44)
    @rx.var
    def c44_7(self) -> str:
        return self._helper44() + str(self.c44_0)

class S45(rx.State):
    v45: int = 45
    items45: list[int] = [1, 2, 3]
    def _helper45(self) -> str:
        return str(self.arg45) + str(self.v45)
    @rx.var
    def c45_0(self) -> int:
        return self.v45 + 0
    @rx.var
    def c45_1(self) -> list[int]:
        return [x * 1 for x in self.items45 if x > self.v45 % 3]
    @rx.var
    async def c45_2(self) -> str:
        o = await self.get_state(S46)
        return o._helper46() + str(self.v45)
    @rx.var
    def c45_3(self) -> str:
        return self._helper45() + str(self.c45_0)
    @rx.var
    def c45_4(self) -> int:
        return self.v45 + 4
    @rx.var
    def c45_5(self) -> list[int]:
        return [x * 5 for x in self.items45 if x > self.v45 % 3]
    @rx.var
    async def c45_6(self) -> str:
        o = await self.get_state(S46)
        return o._helper46() + str(self.v45)
    @rx.var
    def c45_7(self) -> str:
        return self._helper45() + str(self.c45_0)

class S46(rx.State):
    v46: int = 46
    items46: list[int] = [1, 2, 3]
    def _helper46(self) -> str:
        return str(self.arg46) + str(self.v46)
    @rx.var
    def c46_0(self) -> int:
        return self.v46 + 0
    @rx.var
    def c46_1(self) -> list[int]:
        return [x * 1 for x in self.items46 if x > self.v46 % 3]
    @rx.var
    async def c46_2(self) -> str:
        o = await self.get_state(S47)
        return o._helper47() + str(self.v46)
    @rx.var
    def c46_3(self) -> str:
        return self._helper46() + str(self.c46_0)
    @rx.var
    def c46_4(self) -> int:
        return self.v46 + 4
    @rx.var
    def c46_5(self) -> list[int]:
        return [x * 5 for x in self.items46 if x > self.v46 % 3]
    @rx.var
    async def c46_6(self) -> str:
        o = await self.get_state(S47)
        return o._helper47() + str(self.v46)
    @rx.var
    def c46_7(self) -> str:
        return self._helper46() + str(self.c46_0)

class S47(rx.State):
    v47: int = 47
    items47: list[int] = [1, 2, 3]
    def _helper47(self) -> str:
        return str(self.arg47) + str(self.v47)
    @rx.var
    def c47_0(self) -> int:
        return self.v47 + 0
    @rx.var
    def c47_1(self) -> list[int]:
        return [x * 1 for x in self.items47 if x > self.v47 % 3]
    @rx.var
    async def c47_2(self) -> str:
        o = await self.get_state(S48)
        return o._helper48() + str(self.v47)
    @rx.var
    def c47_3(self) -> str:
        return self._helper47() + str(self.c47_0)
    @rx.var
    def c47_4(self) -> int:
        return self.v47 + 4
    @rx.var
    def c47_5(self) -> list[int]:
        return [x * 5 for x in self.items47 if x > self.v47 % 3]
    @rx.var
    async def c47_6(self) -> str:
        o = await self.get_state(S48)
        return o._helper48() + str(self.v47)
    @rx.var
    def c47_7(self) -> str:
        return self._helper47() + str(self.c47_0)

class S48(rx.State):
    v48: int = 48
    items48: list[int] = [1, 2, 3]
    def _helper48(self) -> str:
        return str(self.arg48) + str(self.v48)
    @rx.var
    def c48_0(self) -> int:
        return self.v48 + 0
    @rx.var
    def c48_1(self) -> list[int]:
        return [x * 1 for x in self.items48 if x > self.v48 % 3]
    @rx.var
    async def c48_2(self) -> str:
        o = await self.get_state(S49)
        return o._helper49() + str(self.v48)
    @rx.var
    def c48_3(self) -> str:
        return self._helper48() + str(self.c48_0)
    @rx.var
    def c48_4(self) -> int:
        return self.v48 + 4
    @rx.var
    def c48_5(self) -> list[int]:
        return [x * 5 for x in self.items48 if x > self.v48 % 3]
    @rx.var
    async def c48_6(self) -> str:
        o = await self.get_state(S49)
        return o._helper49() + str(self.v48)
    @rx.var
    def c48_7(self) -> str:
        return self._helper48() + str(self.c48_0)

class S49(rx.State):
    v49: int = 49
    items49: list[int] = [1, 2, 3]
    def _helper49(self) -> str:
        return str(self.arg49) + str(self.v49)
    @rx.var
    def c49_0(self) -> int:
        return self.v49 + 0
    @rx.var
    def c49_1(self) -> list[int]:
        return [x * 1 for x in self.items49 if x > self.v49 % 3]
    @rx.var
    async def c49_2(self) -> str:
        o = await self.get_state(S0)
        return o._helper0() + str(self.v49)
    @rx.var
    def c49_3(self) -> str:
        return self._helper49() + str(self.c49_0)
    @rx.var
    def c49_4(self) -> int:
        return self.v49 + 4
    @rx.var
    def c49_5(self) -> list[int]:
        return [x * 5 for x in self.items49 if x > self.v49 % 3]
    @rx.var
    async def c49_6(self) -> str:
        o = await self.get_state(S0)
        return o._helper0() + str(self.v49)
    @rx.var
    def c49_7(self) -> str:
        return self._helper49() + str(self.c49_0)

def page():
    return rx.text('x')

app = rx.App()
_t0 = time.perf_counter()
for i in range(50):
    app.add_page(page, route=f'/r{i}/[arg{i}]')
ADD_PAGE_S = time.perf_counter() - _t0
