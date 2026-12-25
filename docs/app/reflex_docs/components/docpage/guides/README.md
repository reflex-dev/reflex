# Guide components

Start with [First Thread](../../../../../platform/first_thread.md) for a complete example.
Write headings, numbered steps, links and tables in ordinary Markdown. In the onboarding guides marked with `.docs-onboarding`, a numbered list becomes circled steps as soon as one item opens with a bold or linked title, so open every item with one. Every other numbered list keeps plain numerals. Article sections are separated by a rule above each second-level heading.

## Markdown blocks

Use four backticks around a guide so the body can contain fenced examples.
The Markdown download keeps every choice and troubleshooting answer in reading order.

`````markdown
````md guide-tabs Ways to continue
### Ask a follow-up

```text prompt
Which orders would change status without the one-day allowance?
```

### Make an app

Create a dashboard with a supplier filter.
````
`````

| Block | When to use it | Contents |
| --- | --- | --- |
| `text prompt` | A request readers can copy | Plain text in a three-backtick fence. For a follow-up, test, or schedule use `text prompt copy-only` to keep the reader in the current context. |
| `md guide-tabs <label>` | Mutually exclusive paths | One third-level heading per choice, followed by Markdown. Give the group an accessible label. |
| `md guide-accordion` | Optional answers | One third-level heading per question, followed by Markdown. |
| `md guide-callout <kind>` | A result or important detail | One third-level heading and its body. Choose tip, note, warning or success. |
| `md guide-results` | Sample delivery results | One Markdown table. The Result column marks On time, Late and Open. |
| `md guide-frame [width]` | A screenshot to check | A PNG image (filename stem containing only letters, digits, underscores or hyphens) under `/docs/platform-guides/` with alt text and a plain caption in a separate paragraph. Supply a maximum width in pixels for small dialogs. |
| `md guide-card <icon>` | A next step | A Markdown link to a docs page and a plain description in a separate paragraph. Use a Lucide icon name. |
| `md guide-cards <icons>` | A responsive grid of destinations | One space-separated icon per link and description pair, in order. See the Platform overview. |
| `md guide-links` | The next steps after an article | One Markdown link and one plain description in a separate paragraph per row. |
| `md guide-timeline` | What happens, in order | One numbered list, drawn with small marks in place of numerals. |
| `md guide-meta` | A detail under the opening paragraph, such as the reading time | One short paragraph. |
| `md guide-download` | A sample file | One Markdown link to a file in `/docs/platform-guides/`. |
| `md guide-code <file name>` | A whole file | One fenced code block, shown in full under the file name. |
| `md guide-code-group <label>` | Equivalent examples in different languages | One fenced code block per language. Use a unique label for the group. |

Keep tab and accordion titles unique on the page. Links such as
`#make-an-app` select the corresponding panel. Changing a heading changes its anchor.

## Python components

Use the package entry point when composing a page in Python.

```python
from reflex_docs.components.docpage import guides

guides.tooltip(guides.badge("Beta"), "Available to preview projects.")
guides.file_tree({"app": {"app.py": None}, "assets": {}, "rxconfig.py": None})
guides.code_group(
    ("python", "Python", "print(42)"),
    ("bash", "Shell", "echo 42"),
    label="Display a number",
)
guides.api_example("curl https://example.com/orders", '{"orders": []}')
guides.diagram("flowchart LR\n  A[Orders] --> B[Report]", "The report uses the orders.")
```

| Module | Responsibility |
| --- | --- |
| `elements.py` | Callouts, frames, guide cards, badges and tooltips |
| `disclosure.py` | Tabs, accordions and fragment navigation |
| `prompts.py` | Copy and open actions |
| `reference.py` | Code groups and API examples |
| `tree.py` | Expandable file trees |
| `diagrams.py` | Lazy Mermaid rendering for trusted author content |
| `renderer.py` | Translate Markdown blocks into components |

Export new components from `__init__.py`. For new Markdown syntax, check the plain
export in `agent_files/_plugin.py` and add coverage in `tests/test_platform_guides.py`.
