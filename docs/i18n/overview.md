```python exec
import reflex as rx
```

# Internationalization (i18n)

Reflex supports translating your app into multiple languages through the
[`reflex-i18n`](https://pypi.org/project/reflex-i18n/) package. It covers the
two kinds of text in an app:

- **Static content** — literal strings in your components (labels, buttons,
  headings), translated on the client with `rx.t(...)`.
- **Dynamic content** — strings produced by your state (messages, formatted
  values), translated on the server with `gettext`.

Besides the default locale's catalog, which pages in it render from, only the
visitor's active language is sent to the browser, so adding more locales does
not bloat what each user downloads.

## Installation

```bash
pip install reflex-i18n
```

Then enable it by adding the `I18nPlugin` to your `rxconfig.py`, listing the
locales you support:

```python
import reflex as rx
from reflex_i18n import I18nPlugin

config = rx.Config(
    app_name="myapp",
    plugins=[
        I18nPlugin(locales=["en", "de", "fr"], default_locale="en"),
    ],
)
```

`default_locale` is the language your source strings are written in; pages are
prerendered in it, so it is also the `<html lang>` unless you set
`rx.App(html_lang=...)`. Translations live in `.po` files under `locales/`
(configurable with `catalog_dir=`, a path relative to the app root or an absolute
one, e.g. a directory inside your package). `rx.i18n.configured_locales()`
returns the configured locales, and `rx.i18n.source_locale()` the default one.

Your own content, such as texts people type into a database, may be written in
another language than the source strings. Name it with `content_locale`, so that
code handling translated content knows which language is the original;
`rx.i18n.content_locale()` returns it, the default locale unless set:

```python
I18nPlugin(locales=["de", "en"], default_locale="en", content_locale="de")
```

## Static content with `rx.t`

Wrap literal component strings in `rx.t`. The text you pass is the message in
your default locale; at runtime it is looked up in the active locale's catalog,
falling back to the original text when a translation is missing.

```python
def index():
    return rx.vstack(
        rx.heading(rx.t("Welcome")),
        rx.button(rx.t("Sign in")),
    )
```

### Interpolating values

Use `{name}` placeholders and pass the values as keyword arguments. Values may
be plain data **or state vars** — they interpolate on the client, so they stay
reactive:

```python
class State(rx.State):
    name: str = "Ada"


def greeting():
    return rx.text(rx.t("Hello, {name}!", name=State.name))
```

### Plurals

Pass a `plural` form and a `count`. The correct form is chosen using the active
locale's plural rules, and `count` is also available as the `{count}`
placeholder:

```python
class CartState(rx.State):
    items: int = 1


def cart_label():
    return rx.text(rx.t("{count} item", plural="{count} items", count=CartState.items))
```

A message is either singular or plural: gettext keys catalog entries by their
msgid, so using the same text both with and without `plural` raises an error.
Give one of them a `context` (below) if you need both.

### Disambiguating with context

When the same source text needs different translations in different places,
give it a `context`:

```python
rx.t("Open", context="verb")  # "to open something"
rx.t("Open", context="status")  # "currently open"
```

## Dynamic content with `gettext`

For text generated in your state, import `gettext` (conventionally aliased `_`)
and call it wherever you build the string. It translates into the current
visitor's locale.

The best place is a **computed var**: it re-runs and re-sends the translated
string automatically when the locale changes.

```python
from reflex_i18n import gettext as _


class DashboardState(rx.State):
    unread: int = 0

    @rx.var
    def status(self) -> str:
        return _("You have {n} new messages").format(n=self.unread)
```

The computed var may also call `gettext` through a helper function of your
app's package, such as `def status_label(status): return _(status)`. A helper
from another package is not followed: call `gettext` in the computed var
itself, or declare the dependency with
`@rx.var(deps=[rx.i18n.I18nState.locale])`.

You can also translate at the moment you produce a one-off message, such as in
an event handler:

```python
from reflex_i18n import gettext as _, ngettext


class OrderState(rx.State):
    message: str = ""

    @rx.event
    def checkout(self):
        self.message = _("Order confirmed")

    @rx.event
    def summarize(self, n: int):
        self.message = ngettext("{n} order", "{n} orders", n).format(n=n)
```

`ngettext(singular, plural, n)` handles plurals and `pgettext(context, message)`
handles context, mirroring `rx.t`.

Note: translate at render time (in a computed var) or at the moment you emit a
message. A translated string stored in a plain var earlier will not
re-translate on its own when the locale changes.

### Text defined at import time

A module-level constant or an enum label is created before any visitor has a
locale, so translating it right there would freeze it in the default language.
Mark it with `N_` (short for `gettext_noop`) instead: it returns the text
unchanged, but `reflex i18n extract` adds it to the catalogs. Translate the
value where it is shown, with `rx.t` in a component or `gettext` in state:

```python
from reflex_i18n import N_, gettext as _

EMPTY_CART = N_("Your cart is empty")


def cart_hint():
    return rx.text(rx.t(EMPTY_CART))


class CartState(rx.State):
    hint: str = ""

    @rx.event
    def clear(self):
        self.hint = _(EMPTY_CART)
```

### Outside an event

Event handlers and computed vars translate into their visitor's locale
automatically. Code that runs without a visitor (a background job, a scheduled
report, a message sent to someone else) has no locale until you set one with
`rx.i18n.use_locale`. `gettext` and the `format_*` helpers below follow it:

```python
import datetime

from reflex_i18n import format_date, gettext as _, use_locale


def monthly_report_title(user_locale: str, month: datetime.date) -> str:
    with use_locale(user_locale):
        return _("Report for {month}").format(month=format_date(month))
```

`use_locale` raises a `ValueError` for a locale the plugin does not list.
`rx.i18n.get_locale()` returns the locale in effect, or `None` outside any;
`rx.i18n.current_locale()` returns the default locale there instead, the
locale `gettext` translates into.

A test runs such code without an app, so no plugin has configured the locales
and catalogs yet; `active_i18n_config` activates a configuration for a block.
Its `catalog_dir` is relative to the working directory, so a test run from the
app's directory translates with the app's catalogs, here a `locales/de.po`
translating `Report for {month}` as `Bericht für {month}`:

```python
from reflex_i18n import I18nConfig, active_i18n_config


def test_report_title_in_german():
    with active_i18n_config(I18nConfig(locales=["en", "de"])):
        title = monthly_report_title("de", datetime.date(2026, 1, 31))
    assert title == "Bericht für 31.01.2026"
```

## Translated data

Some text is data rather than part of your app: a product name or a
description entered once per language, stored for example as a
`{locale: text}` dict. `rx.i18n.pick` shows it in the visitor's language:

```python
class ProductState(rx.State):
    description: dict[str, str] = {"en": "Sparkling water", "de": "Mineralwasser"}


def product_card():
    return rx.text(
        rx.i18n.pick(ProductState.description),
        lang=rx.i18n.pick_locale(ProductState.description),
    )
```

When there is no text in the visitor's locale, the server and the browser fall
back in the same order: a text in the same language (`de-AT` takes `de`), the
default locale, the `fallback_locale`, the other configured locales, and
finally any text there is. `rx.i18n.pick_locale` returns the language actually
shown, e.g. for the element's `lang`. The browser re-picks instantly when the
locale changes.

On the server, `pick_translation(texts)` picks for the current visitor (or for
the locale `use_locale` set), and `fallback_chain(locale)` returns the order
itself, each locale followed by its own language (`de-AT`, `de`) and spelled
the way `normalize_locale` spells stored keys. Trying the keys in that order,
e.g. in an SQL `COALESCE`, picks what `pick_translation` picks as long as the
keys are normalized languages without a region; a key like `de-CH` is found
only where the chain names it. `normalize_locale` spells a language
tag the way the plugin does, which keeps stored keys consistent.

## Formatting numbers and dates

Numbers, currencies, percentages and dates are formatted differently per locale
(`1,234.5` vs `1.234,5`, `7/18/2026` vs `18.07.2026`). There are two ways to
format, mirroring static vs dynamic content.

**In components (client-side).** `rx.i18n.number` / `currency` / `percent` /
`date` / `time` / `datetime` format a value in the browser using `Intl`, and
reformat instantly when the locale changes:

```python
import datetime


class PriceState(rx.State):
    quantity: float = 3.5
    total: float = 41.9
    tax_rate: float = 0.19
    created: datetime.datetime = datetime.datetime.now(datetime.timezone.utc)


def price_row():
    return rx.hstack(
        rx.text(rx.i18n.number(PriceState.quantity, max_fraction_digits=2)),
        rx.text(rx.i18n.currency(PriceState.total, "EUR")),
        rx.text(rx.i18n.percent(PriceState.tax_rate, max_fraction_digits=1)),
        rx.text(rx.i18n.date(PriceState.created, length="long")),
    )
```

Curated options — `min_fraction_digits`, `max_fraction_digits`, `grouping`,
`compact`, and `length` (`"short"`/`"medium"`/`"long"`/`"full"`) — cover the
common cases; pass `options={...}` for raw
[`Intl`](https://developer.mozilla.org/docs/Web/JavaScript/Reference/Global_Objects/Intl/NumberFormat)
options. A `None` value (or a date that does not parse) renders as empty text.

**In state (server-side).** Use the `format_*` helpers, e.g. when building a
translated string. Like `gettext`, a computed var using one reformats when the
locale changes:

```python
from reflex_i18n import gettext as _, format_currency


class CartState(rx.State):
    total: float = 0.0

    @rx.var
    def summary(self) -> str:
        return _("Total: {amount}").format(amount=format_currency(self.total, "EUR"))
```

`rx.i18n.locale` exposes the active locale as a var, e.g. to drive
`rx.moment(PriceState.created, locale=rx.i18n.locale)`.

Languages and weekdays have names in every locale too. `rx.i18n.language_name`
names a language tag (`"pt-BR"` shows as "Portugiesisch (Brasilien)" to a German
visitor) and `rx.i18n.weekday` names a weekday, counted from 0 for Monday like
`datetime.date.weekday()`, with `length="long"`, `"short"` or `"narrow"`. Their
server-side counterparts are `format_language` and `format_weekday`.

Two caveats:

- **Naive datetimes client-side** are shown in the visitor's local time zone (a
  datetime with no offset has no absolute meaning). For a fixed zone, use a
  timezone-aware datetime, pass `options={"timeZone": "..."}`, or format
  server-side with `format_datetime`. (Plain dates and times are unambiguous and
  render correctly.)
- Python's `f"{value:,}"` formatting on a numeric var stays `en-US` by design;
  use `rx.i18n.number` for locale-aware output.

## Detecting and switching the locale

On a visitor's first load, the locale is negotiated from their browser's
`Accept-Language`, falling back to `fallback_locale`, which is `default_locale`
unless you set it. Once they pick a language it is remembered in a cookie.
Pages render in `default_locale` first. For a visitor in another language the
app stays hidden from its first client render until that language's messages
have loaded, or for at most 3 seconds, after which it shows the source text.
Text prerendered into a page's HTML shows in `default_locale` until the app
hydrates.

The source language is not always the best guess for a visitor whose browser
asks for none of your locales. An app written in German that also ships English
can send everyone else to English:

```python
I18nPlugin(locales=["de", "en"], default_locale="de", fallback_locale="en")
```

Switch languages with `rx.i18n.set_locale`, which updates both static and
dynamic content:

```python
def language_switcher():
    return rx.hstack(
        rx.button("English", on_click=rx.i18n.set_locale("en")),
        rx.button("Deutsch", on_click=rx.i18n.set_locale("de")),
    )
```

Static (`rx.t`) content updates instantly; dynamic (state) content updates on
the next server round-trip.

Once a page has loaded, the browser follows the locale the server holds for it.
A backend handler can therefore pick the language itself, e.g. the one stored in
a user's profile after they log in:

```python
class AuthState(rx.State):
    @rx.event
    async def on_login(self):
        user = await load_user(self.router.session.client_token)
        return rx.i18n.set_locale(user.language)
```

`rx.i18n.language_switcher()` is a prebuilt switcher with one `<a>` per locale,
labelled with each language's own name ("English", "Deutsch").
Here it switches static and dynamic content just like `set_locale`, and becomes
a set of real crawlable links once URL routing is on (below).

Locales are BCP 47 language tags written with hyphens (`en`, `pt-BR`,
`zh-Hant`) — they double as URL segments and `Intl` tags, so the underscore
spelling is rejected.

## URL-based locales & SEO

The cookie-based default keeps every language on the same URL. That's ideal for
apps (dashboards, authenticated tools), but bad for **SEO**: search engines see
only the default language, because the locale lives in a cookie/state rather
than the URL.

For public sites, opt into **URL-based locales** by giving the plugin a routing
strategy:

```python
from reflex_i18n import I18nPlugin, PathPrefixRouting

config = rx.Config(
    app_name="mysite",
    deploy_url="https://mysite.com",  # used for absolute hreflang hrefs
    plugins=[
        I18nPlugin(
            locales=["en", "de", "fr"],
            default_locale="en",
            routing=PathPrefixRouting(),  # /de/..., /fr/...
        )
    ],
)
```

You write each page **once**; the plugin fans it out into a concrete route per
locale. With the default `PathPrefixRouting(default_at_root=True)`:

- `/pricing` serves the default locale, `/de/pricing` and `/fr/pricing` the
  others (use `default_at_root=False` to prefix every locale).
- Each route is prerendered and carries reciprocal
  `<link rel="alternate" hreflang="...">` (plus `x-default` and `canonical`) in
  its `<head>`, so all languages are discoverable and indexable.
- The locale comes from the **URL**, not a cookie — so each language URL renders
  its own content for crawlers.

Here the switcher's links become real per-locale URLs (crawlers follow them
instead of a cookie swap); you can also build your own with
`rx.i18n.locale_url`:

```python
rx.i18n.language_switcher()  # prebuilt <a> links
rx.link("Deutsch", href=rx.i18n.locale_url("de", "/pricing"))
```

For a switcher with markup of your own, `rx.i18n.alternate_url(locale)` is the
current page's URL in a locale, kept in step with the page the visitor is on:

```python
def language_menu():
    return rx.el.ul(
        *(
            rx.el.li(rx.el.a(label, href=rx.i18n.alternate_url(locale)))
            for locale, label in (("en", "English"), ("de", "Deutsch"))
        ),
        class_name="language-menu",
    )
```

Links between your pages should stay in the visitor's language.
`rx.i18n.localized_url` builds a route's URL in the locale the current page is
built in (see below), so one layout serves every locale:

```python
# /pricing on English pages, /de/pricing on German ones
rx.link(_("Pricing"), href=rx.i18n.localized_url("/pricing"))
```

### Translated paths

A page can have a path of its own in another locale, e.g. a blog post whose
slug is translated. Give the paths in the page's context under
`rx.i18n.PAGE_PATHS_KEY`; its route stays the default locale's path:

```python
app.add_page(
    news,
    route="/news",
    # served at /de/neuigkeiten
    context={rx.i18n.PAGE_PATHS_KEY: {"de": "/neuigkeiten"}},
)
```

The `hreflang` links, the language switcher, `alternate_url`, `locale_url` and
`localized_url` all use the translated path. Only static routes can have one.

A visitor or crawler may still ask for a page's path in another locale, e.g. an
old link to `/de/news`. `rx.i18n.path_redirects()` lists such paths with the
address each should redirect to, for your web server's permanent redirects
(`/de/news` to `/de/neuigkeiten`, `/neuigkeiten` to `/news`). A path that is
another page's own URL is not redirected. `rx.i18n.page_alternates()` lists
every page's path in each locale, keyed by the page's route, as its `hreflang`
links name them, e.g. for a server that sends a visitor to the page in their
language. Both are filled once the app's routes are registered, e.g. in a
plugin's `post_build`.

### Translating while a page is built

With URL routing every route serves exactly one locale, and its page function
runs in it: `rx.i18n.get_locale()` returns the route's locale and `gettext`
translates into it. Text translated this way is plain text in that route's
code, prerendered like any other, so a page that needs no client-side switching
can use `gettext` instead of `rx.t`:

```python
from reflex_i18n import gettext as _


def pricing():
    return rx.heading(_("Pricing"))  # "Preise" on /de/pricing
```

Without URL routing, one route serves every locale, so the page function runs
in none: `gettext` there returns the source text, as does a page's `title` or
`description`. Use `rx.t` for the text of such a page.

A `@rx.memo` component is compiled once for all locales, outside any page:
use `rx.t` inside it, or pass the translated text and `localized_url` links in
as props. A part every page of a locale shows the same way, such as a footer,
can be `@rx.i18n.memo_per_locale` instead: one memo per locale, whose body is
built in that locale, and each page renders its own locale's. The memos are
created when the function is decorated, so the `I18nPlugin` must be configured
before its module is imported:

```python
from reflex_i18n import gettext as _


@rx.i18n.memo_per_locale
def footer() -> rx.Component:
    return rx.el.footer(rx.link(_("Imprint"), href=rx.i18n.localized_url("/imprint")))
```

A page's head is translated the same way: a plain string `title`,
`description` and meta tag `content` is a message, translated into each
route's locale. Mark them with `N_` so `reflex i18n extract` finds them:

```python
from reflex_i18n import N_

app.add_page(
    pricing,
    title=N_("Pricing"),
    description=N_("Plans for every team"),
    meta=[{"property": "og:title", "content": N_("Pricing")}],
)
```

A head text that needs a context is marked with `pgettext_noop(context, message)`
instead, and translated in that context, as `pgettext` does:

```python
from reflex_i18n import pgettext_noop

app.add_page(pricing, title=pgettext_noop("page title", "Pricing"))
```

`rx.i18n.translate(message)` translates a message marked either way where you
render it yourself, e.g. in a page function's own `<meta>` tags: in its
context if it has one, else as `gettext` does.

Notes:

- A head text given as `rx.t` resolves in the default locale (the document
  head is outside the per-route locale provider); give plain strings instead.
- `default_at_root=True` (the default) is recommended for SEO: the default
  locale keeps clean canonical URLs (`/pricing`). With `default_at_root=False`
  every locale is prefixed; visiting an unprefixed path redirects to its
  default-locale address (`/pricing` → `/en/pricing`), and its canonical link
  points there.
- App routes must not start with a configured locale (e.g. a `/de/...` page of
  your own while `de` is configured): those URLs are reserved for the generated
  locale routes, and compilation fails with a clear error.
- The sitemap (`SitemapPlugin`) lists every locale's URL of a page, each
  naming all of them as `xhtml:link` alternates, as its `hreflang` links do.
  A URL no page has in any locale, e.g. a feed's, gets none. A `loc` a page
  configures in its `sitemap` context moves into each locale like its route.
- Each locale route prerenders that language's content, `hreflang`,
  `canonical` and `<html lang>`/`dir`. Unprefixed pages of the default locale
  keep the app-wide `rx.App(html_lang=...)`, which defaults to `default_locale`.

## Translation catalogs

Translations are standard gettext `.po` files, one per locale, under `locales/`:

```text
locales/
  en.po
  de.po
  fr.po
```

A catalog entry pairs the source text (`msgid`) with its translation
(`msgstr`):

```po
msgid "Welcome"
msgstr "Willkommen"

msgid "{count} item"
msgid_plural "{count} items"
msgstr[0] "{count} Artikel"
msgstr[1] "{count} Artikel"
```

You don't write these by hand — the CLI generates and maintains them.

## The `reflex i18n` CLI

Once the plugin is configured, four commands manage your catalogs:

```bash
# Scan the app for rx.t and gettext calls and update every locale's .po file
# (new messages added, translations preserved, removed ones marked obsolete;
# a file with no changed message is left as it is).
reflex i18n extract

# Create a fresh catalog for a new locale.
reflex i18n init es

# Draft the missing translations by machine, flagged fuzzy for review
# (needs a machine translation provider, see below).
reflex i18n translate

# Fail (non-zero exit) if any non-default locale has untranslated or fuzzy
# messages (the default locale holds the source msgids), listing them.
# Useful as a CI check.
reflex i18n check
```

`extract` scans the package holding the app module (`myapp` for
`myapp.myapp`, `site.web` for an `app_module_import` of `site.web.app`), so a
second app living in a subpackage of a larger one extracts its own messages
only.

A typical workflow: run `reflex i18n extract` after adding or changing strings,
fill in the `msgstr` values in each locale's `.po` file, and add
`reflex i18n check` to CI to catch missing translations.

A message that a locale shows in the source language on purpose, e.g. a legal
text you do not translate yet, carries the `read-only` flag in that locale's
catalog. `reflex i18n check` accepts it untranslated, `extract` keeps the flag,
and [Weblate](https://weblate.org) keeps such a string from being edited:

```po
#, read-only
msgid "Privacy policy"
msgstr ""
```

When its source text changes, the entry starts over without the flag, so
`check` asks again.

By default the CLI writes catalogs as `pybabel` does: lines wrapped at 76
characters and each entry's `#:` comment naming every source line using it.
For long texts this makes small edits noisy in review, as an edit above a
message changes its line numbers. Two plugin options change that:

```python
I18nPlugin(
    locales=["en", "de"],
    catalog_width=0,  # never wrap: one line per message
    catalog_locations="file",  # name source files, not lines ("none": neither)
)
```

A translation tool writing the same catalogs should use the same wrapping
(Weblate: the component's "Long lines wrapping" setting). `extract` leaves a
`.po` file's header as it is, only `messages.pot` records when messages were
extracted, so a new message never conflicts with the revision date a
translation tool stamps into the header.

### Your own functions as extraction keywords

An app whose own functions or classes take the text they show, and translate
it themselves, declares the parameters holding it with `rx.i18n.messages`:
`extract` then collects the text of their calls as it does the text of `N_`,
so the calls need no marker.

```python
# my_app/help/blocks.py
import dataclasses

import reflex as rx


@rx.i18n.messages("title", "text")
def instruction(title: str, text: str) -> rx.Component: ...


@rx.i18n.messages("texts")
def check_list(*texts: str) -> rx.Component: ...


@rx.i18n.messages("text", "title")
@dataclasses.dataclass
class Note:
    kind: str
    text: str
    title: str = ""


@rx.i18n.messages("label", context="area")
def menu_item(area: str, label: str) -> rx.Component: ...
```

In a module importing `from my_app.help import blocks as b`,
`b.instruction("Open the menu", "Press the menu key.")`,
`b.check_list("Power on", "Wait for the beep")` and
`b.Note("tip", "Keep the receipt.")` put their texts into the catalogs,
`b.menu_item("file menu", "Open")` its label in the context `file menu`.

- `extract` reads the declarations from the source of the package it scans,
  so `rxconfig.py` lists nothing and nothing is imported. It works out from
  each signature, or a dataclass's or `NamedTuple`'s fields, which position
  and keyword pass a parameter: positional-only and keyword-only parameters,
  `kw_only` and `KW_ONLY` count. A `*texts` parameter makes every positional
  argument from there on a message, `plural=` names the parameter holding the
  plural of a single message. A subclass of a declared class is declared too;
  one whose `__init__` comes from outside the package matches keyword
  arguments only. The decorator returns the function or class unchanged and
  raises `TypeError` at import for a name that is no parameter of it.
- A call matches however its module imports the function: `from my_app.help
  import blocks as b`, `from my_app.help.blocks import instruction as step`, a
  relative import, or a package of the app re-exporting it. A function of the
  same name from anywhere else is left alone.
- Only string literals are collected, implicitly concatenated ones too. A
  variable, an f-string, an empty string or any other expression is left out,
  and a call whose context or plural is no literal is left out entirely. Text
  inside a tuple or list argument is not found either: mark it with `N_`.
- A function or class the app cannot decorate, e.g. a library's, is an
  extraction keyword of the plugin instead.
  `rx.i18n.I18nPlugin(extract_keywords=[rx.i18n.ExtractKeyword.of(card, "title")])`
  takes the imported object and names its parameters the same way;
  `rx.i18n.ExtractKeyword("library.cards.card",
  messages=[rx.i18n.Argument(0, "title")])` names the arguments by position,
  keyword or both without importing it (`messages_from=`, `plural=` and
  `context=` as above). The plugin's keywords
  also apply to the catalogs of a package managed with `--package`, when the
  command runs where the plugin is configured.

### Machine translation drafts

`reflex i18n translate` fills each catalog's missing translations with drafts
from a machine translation provider, configured on the plugin:

```python
import httpx2


class MyTranslationService:
    def __init__(self, url: str):
        self.url = url

    async def translate(self, texts, *, source, target):
        try:
            async with httpx2.AsyncClient() as client:
                response = await client.post(
                    self.url,
                    json={"texts": list(texts), "source": source, "target": target},
                )
                response.raise_for_status()
        except httpx2.HTTPError as e:
            raise rx.i18n.MachineTranslationError(str(e)) from e
        # One translation per text, in order.
        return response.json()["translations"]


I18nPlugin(
    locales=["en", "de"],
    machine_translation=MyTranslationService("https://translate.example.com"),
)
```

Run it after `extract`. Every draft is flagged fuzzy, so `check` keeps failing
until someone has read it, corrected it where needed and removed the flag:
the translation ships with the change, and a person has seen it. Entries that
are fuzzy already or flagged `read-only` stay as they are, and a draft that
loses or changes a placeholder (`{name}`, `{count:,}`, `%(name)s`) is left out
and reported. `--locale de`
drafts one locale only, `--source` names the language of the msgids if it is
not the plugin's `default_locale`.

A provider is any object with an async
`translate(texts, *, source, target) -> list[str]` method that raises
`rx.i18n.MachineTranslationError` when it fails
(`rx.i18n.MachineTranslationProvider` is the protocol).
`rx.i18n.PrefixTranslationProvider` marks texts as `[de] Text` instead, for
tests and demos.

## Translating a library

A package that other apps install marks its text the same way: `rx.t` in
components, `gettext` in state, `N_` for constants. It does not need the apps
using it to translate. Without an `I18nPlugin`, `rx.t` renders the source text
and the `rx.i18n` formatters format in English, as the server-side `format_*`
helpers do outside any locale.

A package can ship its translations too: one `.po` file per locale in a
`locales/` directory inside the package (make sure its distribution includes
them). Manage them from the package's repository, no app needed:

```bash
reflex i18n init de --package my_lib   # create my_lib/locales/de.po
reflex i18n extract --package my_lib   # update the catalogs after changing text
reflex i18n check --package my_lib     # fail on untranslated messages (CI)
```

Extraction finds `gettext`-family calls, `N_` markers, `rx.t` calls and the
calls of an app's extraction keywords with literal text. Text computed at
runtime is invisible to it, so mark it with `N_` where it is defined.

An app uses a package's translations by listing the package:

```python
I18nPlugin(locales=["de", "en"], default_locale="de", catalog_packages=["my_lib"])
```

Its catalogs then translate the package's messages in the browser and on the
server, and `reflex i18n extract` leaves the package's sources out of the app's
own catalogs, also when it is a subpackage of the app's. A message the app's own
code uses stays in the app's catalogs, even if the package uses it too.

## How it works

- `rx.t` compiles to a client-side lookup. At build time Reflex generates one
  small JavaScript catalog per locale, and the browser loads **only the active
  language** on demand.
- `gettext` runs on the server against the locale resolved for the current
  client, so no translation data for other languages is sent to the browser.
- Missing translations always fall back to the source text, so an incomplete
  catalog degrades gracefully rather than showing blank strings.
