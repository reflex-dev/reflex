"""Type definitions for OIDC authentication in Reflex."""

from collections.abc import Callable, Mapping
from types import TracebackType

# TypedDict must come from typing (not typing_extensions): reflex detects
# TypedDict annotations with typing.is_typeddict, which does not recognize
# the typing_extensions form on all versions.
from typing import Any, Protocol, TypedDict


class OIDCUserInfo(TypedDict, total=False):
    """User info resolved from an OIDC provider.

    Declares only ``sub``: per the OIDC spec it is the one claim always returned,
    regardless of the requested scopes. Profile claims such as ``name``,
    ``email`` and ``picture`` appear only when their scope (``profile``,
    ``email``) is granted, so each provider declares the claims it returns on its
    own ``UserInfo`` subclass (e.g. ``GenericOIDCAuthState.UserInfo``).
    Downstream code reads any claim directly off the dict; ``AuthUserState``
    projects the common ones as computed vars, defaulting to ``""`` when absent.

    ``total=False`` because the dict is empty (``{}``) for an anonymous session.

    Attributes:
        sub: The unique subject identifier for the user.
    """

    sub: str


class AsyncHTTPResponse(Protocol):
    """Protocol for HTTP response used in OIDCAuthState."""

    status: int

    async def json(self) -> Any:
        """Parse and return the JSON content of the HTTP response."""
        ...

    async def text(self) -> str:
        """Return the text content of the HTTP response."""
        ...


def is_ok(response: AsyncHTTPResponse) -> bool:
    """Determine if the HTTP response was successful (status code 2xx).

    Returns:
        True when the status code is in the 2xx range.
    """
    return 200 <= response.status < 300


class AsyncHTTPResponseContext(Protocol):
    """Protocol for HTTP response used in OIDCAuthState."""

    async def __aenter__(self) -> AsyncHTTPResponse:
        """Enter the asynchronous context manager."""
        ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Exit the asynchronous context manager."""
        ...


class AsyncHTTPClientProtocol(Protocol):
    """Protocol for HTTP client used in OIDCAuthState."""

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> AsyncHTTPResponseContext:
        """Perform an asynchronous HTTP GET request.

        Args:
            url: The URL to send the GET request to.
            headers: Optional HTTP headers to include in the request.
            data: Optional data to include in the request body (for POST requests).

        Returns:
            An AsyncHTTPResponse object representing the HTTP response.
        """
        ...

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
    ) -> AsyncHTTPResponseContext:
        """Perform an asynchronous HTTP POST request.

        Args:
            url: The URL to send the POST request to.
            headers: Optional HTTP headers to include in the request.
            data: Optional data to include in the request body.

        Returns:
            An AsyncHTTPResponse object representing the HTTP response.
        """
        ...


AsyncHTTPClientGetter = Callable[[], AsyncHTTPClientProtocol]
