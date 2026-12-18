"""Frontend expressions the auth states evaluate in the browser."""

from __future__ import annotations

from typing import Any, Literal

from reflex.vars.base import Var, VarData
from reflex.vars.function import ArgsFunctionOperation


class PromiseVar(Var):
    """A Var representing a JavaScript Promise."""

    def _chain(
        self, js_expr_chain: Literal["then", "catch"], callback: Var
    ) -> PromiseVar:
        """Chain a callback to the promise.

        Args:
            js_expr_chain: The JavaScript expression to chain (then or catch).
            callback: The callback to chain.

        Returns:
            A new PromiseVar with the callback chained.
        """
        callback_var = Var.create(callback)
        return self._replace(
            _js_expr=f"{self!s}.{js_expr_chain}({callback!s})",
            merge_var_data=callback_var._get_all_var_data(),
        )

    def then(self, callback: Var) -> PromiseVar:
        """Chain a callback to the promise.

        Args:
            callback: The callback to chain.

        Returns:
            A new PromiseVar with the callback chained.
        """
        return self._chain("then", callback)

    def catch(self, callback: Var) -> PromiseVar:
        """Chain a callback to handle errors.

        Args:
            callback: The callback to handle errors.

        Returns:
            A new PromiseVar with the error handler chained.
        """
        return self._chain("catch", callback)


def get_backend_url(relative_url: str | Var[str]) -> Var[str]:
    """Get the full backend URL for a given relative URL.

    Use with `fetch` to access backend API endpoints.

    Args:
        relative_url: The relative URL to convert.

    Returns:
        A Var representing the full backend URL.
    """
    backend_url = Var(
        "getBackendURL()",
        _var_data=VarData(imports={"$/utils/state": ["getBackendURL"]}),
    )
    # Resolve against the backend's directory while preserving query parameters.
    # Assigning a URL's pathname directly percent-encodes the query delimiter.
    return ArgsFunctionOperation.create(
        args_names=("path", "backendUrl"),
        return_expr=Var(
            'new URL(path[0] === "/" ? path.slice(1) : path, '
            'new URL("./", backendUrl)).href'
        ),
    )(relative_url, backend_url).to(str)


def fetch(
    url: str | Var[str], options: dict[str, Any] | Var[dict[str, Any]] | None = None
) -> PromiseVar:
    """Fetch a URL as this browser session, sending its client token and cookies.

    Reflex authorizes a client token only together with the session cookie
    issued alongside it, and in dev mode the backend is on another origin than
    the page, where the browser sends cookies only with
    ``credentials: "include"``. That is the default here; ``options`` can
    override it.

    Args:
        url: The URL to fetch.
        options: The options to use for the fetch.

    Returns:
        A PromiseVar representing the eventual result of the fetch.
    """
    call_result = ArgsFunctionOperation.create(
        args_names=("url", "options"),
        return_expr=Var(
            "fetch(url, {credentials: 'include', ...options, headers: {...options.headers, 'X-Reflex-Client-Token': getToken()}})"
        ),
        _var_data=VarData(imports={"$/utils/state": ["getToken"]}),
    )(url, options or {})
    return PromiseVar(
        _js_expr=call_result._js_expr,
        _var_data=call_result._get_all_var_data(),
    )
