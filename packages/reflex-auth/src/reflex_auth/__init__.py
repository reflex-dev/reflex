"""Secure-by-default OpenID Connect authentication for Reflex apps."""

from typing import TYPE_CHECKING

from reflex.utils import lazy_loader

if TYPE_CHECKING:
    from reflex_auth.app import App as App
    from reflex_auth.audit import AuditAction as AuditAction
    from reflex_auth.audit import AuditContext as AuditContext
    from reflex_auth.audit import AuditHook as AuditHook
    from reflex_auth.audit import AuditOutcome as AuditOutcome
    from reflex_auth.decorators import event as event
    from reflex_auth.decorators import field as field
    from reflex_auth.decorators import page as page
    from reflex_auth.decorators import var as var
    from reflex_auth.mock import MOCK_AUTH_COOKIE as MOCK_AUTH_COOKIE
    from reflex_auth.mock import MOCK_AUTH_SECRET_ENV as MOCK_AUTH_SECRET_ENV
    from reflex_auth.mock import MockAuthError as MockAuthError
    from reflex_auth.mock import sign_mock_identity as sign_mock_identity
    from reflex_auth.oidc.state import (
        LOGGED_OUT_IN_ANOTHER_TAB as LOGGED_OUT_IN_ANOTHER_TAB,
    )
    from reflex_auth.oidc.state import REFRESH_FAILED as REFRESH_FAILED
    from reflex_auth.oidc.state import (
        SESSION_ENDED_AT_PROVIDER as SESSION_ENDED_AT_PROVIDER,
    )
    from reflex_auth.oidc.state import TOKENS_INVALID as TOKENS_INVALID
    from reflex_auth.oidc.state import GenericOIDCAuthState as GenericOIDCAuthState
    from reflex_auth.oidc.state import OIDCAuthState as OIDCAuthState
    from reflex_auth.oidc.state import SessionEndReason as SessionEndReason
    from reflex_auth.oidc.state import holds_any_token as holds_any_token
    from reflex_auth.oidc.types import OIDCUserInfo as OIDCUserInfo
    from reflex_auth.pages import auth_page as auth_page
    from reflex_auth.pages import default_callback_page as default_callback_page
    from reflex_auth.pages import default_forbidden_page as default_forbidden_page
    from reflex_auth.pages import default_login_page as default_login_page
    from reflex_auth.pages import default_logout_page as default_logout_page
    from reflex_auth.plugin import AuthPlugin as AuthPlugin
    from reflex_auth.types import AuthContext as AuthContext
    from reflex_auth.types import AuthProvider as AuthProvider
    from reflex_auth.types import EventAuthContext as EventAuthContext
    from reflex_auth.types import PageAuthContext as PageAuthContext
    from reflex_auth.types import VarAuthContext as VarAuthContext
    from reflex_auth.user_state import AuthUserState as AuthUserState
    from reflex_auth.user_state import User as User

# Everything is attached lazily: importing the providers eagerly would pull in
# modules that call get_config() while rxconfig is still being assigned.
_SUBMOD_ATTRS = {
    "app": ["App"],
    "audit": ["AuditAction", "AuditContext", "AuditHook", "AuditOutcome"],
    "decorators": ["event", "field", "page", "var"],
    "mock": [
        "MOCK_AUTH_COOKIE",
        "MOCK_AUTH_SECRET_ENV",
        "MockAuthError",
        "sign_mock_identity",
    ],
    "oidc.state": [
        "LOGGED_OUT_IN_ANOTHER_TAB",
        "REFRESH_FAILED",
        "SESSION_ENDED_AT_PROVIDER",
        "TOKENS_INVALID",
        "GenericOIDCAuthState",
        "OIDCAuthState",
        "SessionEndReason",
        "holds_any_token",
    ],
    "oidc.types": ["OIDCUserInfo"],
    "pages": [
        "auth_page",
        "default_callback_page",
        "default_forbidden_page",
        "default_login_page",
        "default_logout_page",
    ],
    "plugin": ["AuthPlugin"],
    "types": [
        "AuthContext",
        "AuthProvider",
        "EventAuthContext",
        "PageAuthContext",
        "VarAuthContext",
    ],
    "user_state": ["AuthUserState", "User"],
}

__getattr__, __dir__, __all__ = lazy_loader.attach(__name__, submod_attrs=_SUBMOD_ATTRS)
