"""Optional Mermaid illustrations for trusted, author-written docs examples."""

import reflex as rx


class _Diagram(rx.el.Div):
    """Install Mermaid only when a page actually includes a diagram."""

    lib_dependencies = ["mermaid@11.15.0"]


# React runs the ref only in the browser. Keep the caption in the HTML so the
# explanation remains available before hydration or if rendering fails.
_RENDER_DIAGRAM = rx.vars.FunctionStringVar.create(
    """(element) => {
        if (!element) return;
        const source = element.dataset.mermaidSource;
        if (element.dataset.renderedSource === source) return;
        let active = true;
        const observer = new IntersectionObserver(async ([entry]) => {
            if (!entry.isIntersecting) return;
            observer.disconnect();
            try {
                const {default: mermaid} = await import('mermaid');
                if (!active) return;
                mermaid.initialize({
                    startOnLoad: false,
                    securityLevel: 'strict',
                    suppressErrorRendering: true,
                    htmlLabels: false,
                    theme: 'neutral'
                });
                const id = 'docs-diagram-' + crypto.randomUUID();
                const {svg} = await mermaid.render(id, source);
                if (!active) return;
                element.innerHTML = svg;
                element.dataset.renderedSource = source;
            } catch {
                if (active) element.replaceChildren();
            }
        }, {rootMargin: '200px'});
        observer.observe(element);
        return () => { active = false; observer.disconnect(); };
    }"""
)


def diagram(source: str, caption: str) -> rx.Component:
    """Render a static Mermaid example when the reader scrolls near it.

    Args:
        source: A trusted Mermaid definition authored in the docs.
        caption: A plain-language description that stands on its own.

    Returns:
        A responsive figure with a visible, server-rendered text alternative.
    """
    return rx.el.figure(
        _Diagram.create(
            aria_hidden=True,
            custom_attrs={"data-mermaid-source": source, "ref": _RENDER_DIAGRAM},
            class_name="overflow-x-auto [&_svg]:mx-auto [&_svg]:h-auto dark:[&_svg]:invert",
        ),
        rx.el.figcaption(caption, class_name="text-sm leading-5 text-muted-foreground"),
        custom_attrs={"data-docs-diagram": ""},
        class_name="mb-5 flex flex-col gap-3 rounded-xl border border-border bg-card p-4",
    )
