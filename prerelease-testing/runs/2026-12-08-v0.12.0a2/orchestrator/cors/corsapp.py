from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

import reflex as rx


async def hello(request):
    return JSONResponse({"hi": 1})


async def echo(request):
    return JSONResponse(await request.json())


api = Starlette(routes=[Route("/api/hello", hello), Route("/api/echo", echo, methods=["POST"])])


class S(rx.State):
    n: int = 0

    def inc(self):
        self.n += 1


def index():
    return rx.vstack(rx.text(S.n, id="n"), rx.button("inc", on_click=S.inc, id="inc"))


app = rx.App(api_transformer=api)
app.add_page(index)
