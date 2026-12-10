

# a4 feature checks: #8185 (rx.html / rx.markdown sanitize) and #8183 (script urls in redirect/download)
H_DEFAULT = '<b style="color:red">bold</b><img src="x" onerror="window.__pwned_html_default=1"><style>body{outline:5px solid red}</style>'
M_DEFAULT = 'Math $x^2$ and a footnote[^1].\n\n<iframe srcdoc="<script>parent.__pwned_md_default=1</script>"></iframe>\n\n[^1]: the note'

# Record console errors from the first script on, so prod hydration errors are seen too.
ERR_HOOK = (
    "window.__errs=[];(function(){const oe=console.error;console.error=function(...a){"
    "window.__errs.push(a.map(x=>{try{return typeof x==='string'?x:(x&&x.message)||JSON.stringify(x)}catch(e){return String(x)}}).join(' ').slice(0,300));"
    "return oe.apply(this,a)};window.addEventListener('error',e=>window.__errs.push('onerror: '+e.message));})();"
)


class F(rx.State):
    html_default: str = H_DEFAULT
    html_dyn: str = ""
    html_unsafe: str = ""
    md_default: str = M_DEFAULT
    md_dyn: str = ""
    md_unsafe: str = ""
    next_url: str = ""
    var_redirect: str = ""
    var_download: str = ""
    loaded: bool = False

    @rx.event
    def load(self):
        self.html_dyn = '<i>dyn</i><img src="y" onerror="window.__pwned_html_dyn=1">'
        self.html_unsafe = '<img src="u" onerror="window.__unsafe_html_ran=1">'
        self.md_dyn = 'dyn\n\n<iframe srcdoc="<script>parent.__pwned_md_dyn=1</script>"></iframe>'
        self.md_unsafe = 'unsafe\n\n<iframe srcdoc="<script>parent.__unsafe_md_ran=1</script>"></iframe>'
        self.next_url = self.router.url.query_parameters.get("next", "")
        self.var_redirect = "javascript:window.__pwned_go_var=1"
        self.var_download = "javascript:window.__pwned_dl_var=1"
        self.loaded = True

    @rx.event
    def go_js(self):
        return rx.redirect("javascript:window.__pwned_redirect=1")

    @rx.event
    def go_js_case(self):
        return rx.redirect(" JaVaScRiPt:window.__pwned_redirect_case=1")

    @rx.event
    def go_data(self):
        return rx.redirect("data:text/html,<script>alert(1)</script>")

    @rx.event
    def go_next(self):
        return rx.redirect(self.next_url)

    @rx.event
    def go_ok(self):
        return rx.redirect("/other")

    @rx.event
    def dl_js(self):
        return rx.download(url=rx.Var.create("javascript:window.__pwned_dl=1"))

    @rx.event
    def dl_inject(self):
        return rx.download(url="/files/;window.__pwned_dl_inject=1;getBackendURL(env.UPLOAD)")

    @rx.event
    def dl_upload(self):
        return rx.download(url=rx.get_upload_url("a.txt"))

    @rx.event
    def dl_data(self):
        return rx.download(data="hello data", filename="h.txt")


def feat():
    return rx.vstack(
        rx.el.script(ERR_HOOK),
        rx.text(F.loaded.to_string(), id="loaded"),
        rx.html('<span id="lit">literal</span><img src="l" onerror="window.__literal_html_ran=1">', id="h_literal"),
        rx.html(F.html_default, id="h_default"),
        rx.html(F.html_dyn, id="h_dyn"),
        rx.html(F.html_unsafe, sanitize=False, id="h_unsafe"),
        rx.box(rx.markdown(F.md_default), id="m_default"),
        rx.box(rx.markdown(F.md_dyn), id="m_dyn"),
        rx.box(rx.markdown(F.md_unsafe, sanitize=False), id="m_unsafe"),
        *[rx.button(n, on_click=getattr(F, n), id=n) for n in ("go_js", "go_js_case", "go_data", "go_next", "dl_js", "dl_inject", "dl_upload", "dl_data", "go_ok")],
        rx.button("go_var", on_click=rx.redirect(F.var_redirect), id="go_var"),
        rx.button("dl_var", on_click=rx.download(url=F.var_download), id="dl_var"),
    )


def other():
    return rx.text("other page", id="other")


app.add_page(feat, route="/feat", on_load=F.load)
app.add_page(other, route="/other")
