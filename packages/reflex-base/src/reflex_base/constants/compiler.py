"""Compiler variables."""

import dataclasses
import enum
from enum import Enum
from types import SimpleNamespace

from reflex_base.constants import Dirs
from reflex_base.utils.imports import ImportVar

# The prefix used to create setters for state vars.
SETTER_PREFIX = "set_"

# The file used to specify no compilation.
NOCOMPILE_FILE = "nocompile"


class Ext(SimpleNamespace):
    """Extension used in Reflex."""

    # The extension for JS files.
    JS = ".js"
    # The extension for JSX files.
    JSX = ".jsx"
    # The extension for python files.
    PY = ".py"
    # The extension for css files.
    CSS = ".css"
    # The extension for zip files.
    ZIP = ".zip"
    # The extension for executable files on Windows.
    EXE = ".exe"
    # The extension for markdown files.
    MD = ".md"


class CompileVars(SimpleNamespace):
    """The variables used during compilation."""

    # The expected variable name where the rx.App is stored.
    APP = "app"
    # The expected variable name where the API object is stored for deployment.
    API = "api"
    # The name of the router variable.
    ROUTER = "router"
    # The name of the socket variable.
    SOCKET = "socket"
    # The name of the variable to hold API results.
    RESULT = "result"
    # The name of the final variable.
    FINAL = "final"
    # The name of the process variable.
    PROCESSING = "processing"
    # The name of the state variable.
    STATE = "state"
    # The name of the events variable.
    EVENTS = "events"
    # The name of the initial hydrate event.
    HYDRATE = "hydrate"
    # The name of the event sent on (re)connect: hydrate plus on_load in one step.
    HYDRATE_AND_LOAD = "hydrate_and_load"
    # The key of the socket.io CONNECT auth packet that carries the boot event.
    CONNECT_AUTH_EVENT = "event"
    # The key of the CONNECT auth packet that carries the hash of the state
    # tree the frontend was compiled for; an old frontend sends none.
    CONNECT_AUTH_STATE_SCHEMA = "state_schema"
    # The key of the CONNECT auth packet that carries the tab's client token,
    # kept out of the socket URL so request logs never record it.
    CONNECT_AUTH_TOKEN = "token"
    # The key of the CONNECT auth packet that carries the id of the page load,
    # which tells a reconnect of the page from a reload.
    CONNECT_AUTH_PAGE = "page"
    # The key of the CONNECT auth packet that carries the backend root url the
    # page resolved, which only the browser knows behind same-origin detection.
    CONNECT_AUTH_BACKEND_URL = "backend_url"
    # The payload key of hydrate_and_load telling that the frontend applies
    # patches of large vars; it is passed as a keyword argument.
    PAYLOAD_PATCHES = "patches"
    # Payload keys of hydrate_and_load / update_vars_internal; they are passed
    # through as handler kwargs, so they must match those parameter names.
    PAYLOAD_VARS = "vars"
    PAYLOAD_HASHES = "hashes"
    # The name of the is_hydrated variable.
    IS_HYDRATED = "is_hydrated"
    # The name of the function to add events to the queue.
    ADD_EVENTS = "addEvents"
    # The name of the function to apply event actions before invoking a target.
    APPLY_EVENT_ACTIONS = "applyEventActions"
    # The name of the var storing any connection error.
    CONNECT_ERROR = "connectErrors"
    # The name of the function for converting a dict to an event.
    TO_EVENT = "ReflexEvent"
    # The name of the internal on_load event.
    ON_LOAD_INTERNAL = "reflex___state____on_load_internal_state.on_load_internal"
    # The name of the internal event to update generic state vars.
    UPDATE_VARS_INTERNAL = (
        "reflex___state____update_vars_internal_state.update_vars_internal"
    )
    # The name of the internal event asking for vars whose patch was missed.
    RESEND_VARS = "reflex___state____update_vars_internal_state.resend_vars"
    # The name of the frontend event exception state
    FRONTEND_EXCEPTION_STATE = "reflex___state____frontend_event_exception_state"
    # The full name of the frontend exception state
    FRONTEND_EXCEPTION_STATE_FULL = (
        f"reflex___state____state.{FRONTEND_EXCEPTION_STATE}"
    )


class PageNames(SimpleNamespace):
    """The name of basic pages deployed in the frontend."""

    # The name of the index page.
    INDEX_ROUTE = "index"
    # The name of the app root page.
    APP_ROOT = "root.jsx"
    # The root stylesheet filename.
    STYLESHEET_ROOT = "__reflex_global_styles"
    # The name of the document root page.
    DOCUMENT_ROOT = "_document.js"
    # The name of the theme page.
    THEME = "theme"
    # The module containing components.
    COMPONENTS = "components"
    # The module containing shared stateful components
    STATEFUL_COMPONENTS = "stateful_components"


class Embed(SimpleNamespace):
    """Public artifacts for ``mount_target`` (embed) builds.

    These paths form the host-page contract: a host script tag points at
    ``ENTRY_PATH`` (relative to the frontend origin), which loads the route
    manifest at ``MANIFEST_FILE`` and dispatches into the embedded app. They
    are intentionally stable across dev and prod so the same host HTML works
    in both modes.
    """

    # Host pages reference this path (e.g. ``<script src="/app/entry.client.js">``).
    # In dev, Vite serves the source file at this URL; in prod, a shim emitted
    # by ``_emit_stable_entry_bootloader`` re-exports the hashed Vite entry.
    ENTRY_PATH = "app/entry.client.js"
    # Embed-aware variant of the entry, swapped in only when ``mount_target``
    # is set so non-embed builds remain byte-identical to the framework default.
    ENTRY_EMBED_TEMPLATE = "app/entry.client.embed.js"
    # Compile-time-emitted route manifest the embed entry imports at runtime.
    MANIFEST_FILE = "__reflex_embed_manifest.js"


class ComponentName(Enum):
    """Component names."""

    BACKEND = "Backend"
    FRONTEND = "Frontend"

    def zip(self):
        """Give the zip filename for the component.

        Returns:
            The lower-case filename with zip extension.
        """
        return self.value.lower() + Ext.ZIP


class CompileContext(str, Enum):
    """The context in which the compiler is running."""

    RUN = "run"
    EXPORT = "export"
    DEPLOY = "deploy"
    UNDEFINED = "undefined"


class Imports(SimpleNamespace):
    """Common sets of import vars."""

    # ``addEvents`` is a module-level callable populated by
    # ``EventLoopProvider``; importing it sidesteps the lexical-scope
    # constraint a ``useContext(EventLoopContext)`` hoist would impose.
    EVENTS = {
        f"$/{Dirs.CONTEXTS_PATH}": [ImportVar(tag=CompileVars.ADD_EVENTS)],
        f"$/{Dirs.STATE_PATH}": [
            ImportVar(tag=CompileVars.TO_EVENT),
            ImportVar(tag=CompileVars.APPLY_EVENT_ACTIONS),
        ],
    }

    # ``connectErrors`` is reactive — it drives connection-banner
    # re-renders — so its consumers still go through ``useContext``.
    CONNECT_ERRORS = {
        "react": [ImportVar(tag="useContext")],
        f"$/{Dirs.CONTEXTS_PATH}": [ImportVar(tag="EventLoopContext")],
    }


class Hooks(SimpleNamespace):
    """Common sets of hook declarations."""

    # Kept for legacy callers that still key off this string; the
    # compiler no longer auto-hoists it.
    EVENTS = f"const [{CompileVars.ADD_EVENTS}, {CompileVars.CONNECT_ERROR}] = useContext(EventLoopContext);"
    CONNECT_ERRORS = (
        f"const {CompileVars.CONNECT_ERROR} = useContext(EventLoopContext)[1];"
    )

    class HookPosition(enum.Enum):
        """Deprecated: hooks render in the order they are declared and merged."""

        INTERNAL = "internal"
        PRE_TRIGGER = "pre_trigger"
        POST_TRIGGER = "post_trigger"


class MemoizationDisposition(enum.Enum):
    """The conditions under which a component should be memoized."""

    # If the component uses state or events, it should be memoized.
    STATEFUL = "stateful"
    ALWAYS = "always"
    NEVER = "never"


@dataclasses.dataclass(frozen=True)
class MemoizationMode:
    """The mode for memoizing a Component."""

    # The conditions under which the component should be memoized.
    disposition: MemoizationDisposition = MemoizationDisposition.STATEFUL

    # Whether children of this component should be memoized first.
    recursive: bool = True


DATA_UNDERSCORE = "data_"
DATA_DASH = "data-"
ARIA_UNDERSCORE = "aria_"
ARIA_DASH = "aria-"

SPECIAL_ATTRS = (
    DATA_UNDERSCORE,
    DATA_DASH,
    ARIA_UNDERSCORE,
    ARIA_DASH,
)


class SpecialAttributes(enum.Enum):
    """Special attributes for components.

    These are placed in custom_attrs and rendered as-is rather than converting
    to a style prop.
    """

    @classmethod
    def is_special(cls, attr: str) -> bool:
        """Check if the attribute is special.

        Args:
            attr: the attribute to check

        Returns:
            True if the attribute is special.
        """
        return attr.startswith(SPECIAL_ATTRS)


class ResetStylesheet(SimpleNamespace):
    """Constants for CSS reset stylesheet."""

    # The filename of the CSS reset file.
    FILENAME = "__reflex_style_reset.css"
