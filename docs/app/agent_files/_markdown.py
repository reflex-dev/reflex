"""Translate docs-only presentation syntax into portable Markdown."""

import re

# Match a whole block so a literal directive inside a code example stays intact.
_FENCE = re.compile(
    r"^(?P<ticks>`{3,})(?P<info>[^`\n]*)\n(?P<body>.*?)^(?P=ticks)[ \t]*$",
    re.MULTILINE | re.DOTALL,
)


def _publication_info(info: str) -> str:
    """Ignore the browser coverage flag when publishing Python fences.

    Args:
        info: The fence's language and options.

    Returns:
        The fence info used for presentation.
    """
    tokens = info.split()
    if tokens[:1] == ["python"]:
        return " ".join(token for token in tokens if token != "notest")
    return info.strip()


def _block(match: re.Match[str]) -> str:
    ticks, info, body = match.groups()
    language, _, options = _publication_info(info).partition(" ")
    if language == "python" or (language == "text" and options.startswith("prompt")):
        label = {"exec": "**Example setup**", "eval": "**Preview code**"}.get(options)
        prefix = f"{label}\n\n" if label else ""
        return f"{prefix}{ticks}{language}\n{body}{ticks}"
    if language != "md":
        return match[0]

    kind, _, detail = options.partition(" ")
    content = body.strip()
    if kind == "video":
        return f"[{content.removeprefix('# ')}]({detail})"
    if kind in {"alert", "warning", "faq", "definition"}:
        if kind in {"faq", "definition"}:
            # Keep Python comments and other fenced samples verbatim.
            parts = []
            start = 0
            for example in _FENCE.finditer(content):
                parts.append(
                    re.sub(r"(?m)^# ", "### ", content[start : example.start()])
                )
                parts.append(_block(example))
                start = example.end()
            parts.append(re.sub(r"(?m)^# ", "### ", content[start:]))
            return "".join(parts)
        else:
            label = detail or ("note" if kind == "alert" else kind)
            content = f"**{label.capitalize()}** — {content.removeprefix('# ')}"
    elif kind in {"guide-tabs", "guide-code-group"}:
        content = f"**{detail}**\n\n{content}"
    elif kind == "guide-callout":
        content = f"**{detail.capitalize()}**\n\n{content}"
    elif kind not in {"tabs", "tutorial-intro", "section"} and not kind.startswith(
        "guide-"
    ):
        return match[0]
    return _FENCE.sub(_block, content)


def readable_markdown(source: str) -> str:
    """Put the topic before setup code and omit site-only template metadata."""
    source = re.sub(
        r"\A---\n.*?\n---[ \t]*\n", "", source, count=1, flags=re.DOTALL
    ).strip()
    # Keep release requirements next to their topic in standalone snippets.
    source = re.sub(r"\A(_New in [^\n]+_)\n+([#] [^\n]+)", r"\2\n\n\1", source)
    # The post-build renderer replaces pages made entirely from render helpers.
    # Keep their markers until then so it can distinguish them from user examples.
    if (
        source.startswith("```python")
        and not _FENCE.sub(
            lambda m: (
                ""
                if _publication_info(m["info"]) in {"python eval", "python exec"}
                else m[0]
            ),
            source,
        ).strip()
    ):
        return source
    # Some pages define imports or a complete preview before the first heading.
    setup = _FENCE.match(source)
    if setup and _publication_info(setup["info"]) in {"python exec", "python exec box"}:
        article = source[setup.end() :].lstrip()
        if article.startswith("# "):
            # Keep the summary and prerequisites next to the page title.
            # Stop at the opening fence, even for non-Python samples that
            # contain literal headings. Include a tutorial's introductory prose.
            intro = _FENCE.search(article)
            start = (
                intro.end()
                if intro and intro["info"].startswith("md tutorial-intro")
                else 0
            )
            boundary = re.compile(
                r"^(?:## |[ \t]*(?:`{3,}|~{3,}))", re.MULTILINE
            ).search(article, start)
            index = boundary.start() if boundary else len(article)
            source = "\n\n".join(
                part
                for part in (article[:index].rstrip(), setup[0], article[index:])
                if part
            )
    # Older alerts sometimes close a sample and its container with adjacent
    # three-tick fences. Give the outer block its own delimiter for export.
    source = re.sub(
        r"^```(md alert[^\n]*\n(?:(?!^```).)*?^```python[^\n]*\n(?:(?!^```).)*?^```\n)^```$",
        r"````\1````",
        source,
        flags=re.MULTILINE | re.DOTALL,
    )
    return _FENCE.sub(_block, source)
