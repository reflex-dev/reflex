"""The route decorator and associated variables and functions."""

from __future__ import annotations

import functools
import re
from collections.abc import Callable

from reflex_base import constants


def verify_route_validity(route: str) -> None:
    """Verify if the route is valid, and throw an error if not.

    Args:
        route: The route that need to be checked

    Raises:
        ValueError: If the route is invalid.
    """
    route_parts = route.removeprefix("/").split("/")
    for i, part in enumerate(route_parts):
        if constants.RouteRegex.SLUG.fullmatch(part):
            continue
        if not part.startswith("[") or not part.endswith("]"):
            msg = (
                f"Route part `{part}` is not valid. Reflex only supports "
                "alphabetic characters, underscores, and hyphens in route parts. "
            )
            raise ValueError(msg)
        if part.startswith(("[[...", "[...")):
            if part != constants.RouteRegex.SPLAT_CATCHALL:
                msg = f"Catchall pattern `{part}` is not valid. Only `{constants.RouteRegex.SPLAT_CATCHALL}` is allowed."
                raise ValueError(msg)
            if i != len(route_parts) - 1:
                msg = f"Catchall pattern `{part}` must be at the end of the route."
                raise ValueError(msg)
            continue
        if part.startswith("[["):
            if constants.RouteRegex.OPTIONAL_ARG.fullmatch(part):
                continue
            msg = (
                f"Route part `{part}` with optional argument is not valid. "
                "Reflex only supports optional arguments that start with an alphabetic character or underscore, "
                "followed by alphanumeric characters or underscores."
            )
            raise ValueError(msg)
        if not constants.RouteRegex.ARG.fullmatch(part):
            msg = (
                f"Route part `{part}` with argument is not valid. "
                "Reflex only supports argument names that start with an alphabetic character or underscore, "
                "followed by alphanumeric characters or underscores."
            )
            raise ValueError(msg)


def get_route_args(route: str) -> dict[str, str]:
    """Get the dynamic arguments for the given route.

    Args:
        route: The route to get the arguments for.

    Returns:
        The route arguments.
    """
    args = {}

    def _add_route_arg(arg_name: str, type_: str):
        if arg_name in args:
            msg = (
                f"Arg name `{arg_name}` is used more than once in the route `{route}`."
            )
            raise ValueError(msg)
        args[arg_name] = type_

    # Regex to check for route args.
    argument_regex = constants.RouteRegex.ARG
    optional_argument_regex = constants.RouteRegex.OPTIONAL_ARG

    # Iterate over the route parts and check for route args.
    for part in route.split("/"):
        if part == constants.RouteRegex.SPLAT_CATCHALL:
            _add_route_arg("splat", constants.RouteArgType.LIST)
            break

        optional_argument = optional_argument_regex.match(part)
        if optional_argument:
            _add_route_arg(optional_argument.group(1), constants.RouteArgType.SINGLE)
            continue

        argument = argument_regex.match(part)
        if argument:
            _add_route_arg(argument.group(1), constants.RouteArgType.SINGLE)
            continue

    return args


def replace_brackets_with_keywords(input_string: str) -> str:
    """Replace brackets and everything inside it in a string with a keyword.

    Example:
        >>> replace_brackets_with_keywords("/posts")
        '/posts'
        >>> replace_brackets_with_keywords("/posts/[slug]")
        '/posts/__SINGLE_SEGMENT__'
        >>> replace_brackets_with_keywords("/posts/[slug]/comments")
        '/posts/__SINGLE_SEGMENT__/comments'
        >>> replace_brackets_with_keywords("/posts/[[slug]]")
        '/posts/__DOUBLE_SEGMENT__'
        >>> replace_brackets_with_keywords("/posts/[[...splat]]")
        '/posts/__DOUBLE_CATCHALL_SEGMENT__'

    Args:
        input_string: String to replace.

    Returns:
        new string containing keywords.
    """
    # Replace [<slug>] with __SINGLE_SEGMENT__
    return constants.RouteRegex.ARG.sub(
        constants.RouteRegex.SINGLE_SEGMENT,
        # Replace [[slug]] with __DOUBLE_SEGMENT__
        constants.RouteRegex.OPTIONAL_ARG.sub(
            constants.RouteRegex.DOUBLE_SEGMENT,
            # Replace [[...splat]] with __DOUBLE_CATCHALL_SEGMENT__
            input_string.replace(
                constants.RouteRegex.SPLAT_CATCHALL,
                constants.RouteRegex.DOUBLE_CATCHALL_SEGMENT,
            ),
        ),
    )


def get_route_branches(keyworded_route: str) -> list[list[str]]:
    """Get the segments of a route with each optional one left out and filled in.

    Example:
        >>> get_route_branches("posts/__DOUBLE_SEGMENT__")
        [['posts'], ['posts', '__SINGLE_SEGMENT__']]

    Args:
        keyworded_route: The route with keywords.

    Returns:
        The segments of every branch of the route.
    """
    branches = [[]]
    if keyworded_route == constants.PageNames.INDEX_ROUTE:
        return branches
    for part in keyworded_route.split("/"):
        if part == constants.RouteRegex.DOUBLE_SEGMENT:
            branches += [
                [*branch, constants.RouteRegex.SINGLE_SEGMENT] for branch in branches
            ]
        else:
            branches = [[*branch, part] for branch in branches]
    return branches


def get_branch_score(branch: list[str]) -> int:
    """Get the specificity of a route branch.

    The larger the number, the more specific the branch is. The values are the
    ones React Router uses: 1 per segment, plus 10 if it is static or 3 if it is
    dynamic, and 2 for a page or -2 for a catchall.

    Args:
        branch: The segments of the branch.

    Returns:
        The score of the branch.
    """
    if branch and branch[-1] == constants.RouteRegex.DOUBLE_CATCHALL_SEGMENT:
        return get_branch_score(branch[:-1]) - 3
    return 2 + sum(
        4 if part == constants.RouteRegex.SINGLE_SEGMENT else 11 for part in branch
    )


def get_branch_regex(branch: list[str]) -> re.Pattern:
    """Get the regex pattern for a route branch.

    Args:
        branch: The segments of the branch.

    Returns:
        A compiled regex pattern for the branch.
    """
    regex_parts = []
    for part in branch:
        if part == constants.RouteRegex.SINGLE_SEGMENT:
            # Match a single segment (/slug)
            regex_parts.append(r"/[^/]+")
        elif part == constants.RouteRegex.DOUBLE_CATCHALL_SEGMENT:
            # The frontend compiles this to React Router's `*`, which matches the
            # route and its descendants only, so the segment separator is required.
            regex_parts.append("(/.*)?")
        else:
            regex_parts.append(re.escape("/" + part))
    # Join the regex parts and compile the regex
    regex_pattern = "".join(regex_parts)
    regex_pattern = f"^{regex_pattern}/?$"
    # React Router matches route paths case-insensitively by default, folding
    # ASCII letters only (its regex has no "u" flag).
    return re.compile(regex_pattern, re.IGNORECASE | re.ASCII)


def get_router(routes: list[str]) -> Callable[[str], str | None]:
    """Get a function that computes the route for a given path.

    When several routes match a path, the function returns the one React Router
    renders, so that ``on_load`` events run for the page the user sees.

    Args:
        routes: A list of routes to match against.

    Returns:
        A function that takes a path and returns the first matching route,
        or None if no match is found.
    """
    from reflex.compiler.utils import get_page_import_specifier

    keyworded_routes = {
        replace_brackets_with_keywords(route): route for route in routes
    }
    ranked_branches = []
    for keyworded_route, route in keyworded_routes.items():
        # React Router breaks ties by the longest route file name.
        file = get_page_import_specifier(route)
        ranked_branches.extend(
            (-get_branch_score(branch), -len(file), file, branch, route)
            for branch in get_route_branches(keyworded_route)
        )
    regexed_routes = [
        (get_branch_regex(branch), route)
        for *_, branch, route in sorted(ranked_branches)
    ]

    @functools.lru_cache(maxsize=4096)
    def get_route(path: str) -> str | None:
        """Get the first route matching a path.

        Memoized per path: matching is a linear regex scan over every route,
        paid on every event otherwise.

        The path must be relative to ``frontend_path``, which is how the
        frontend reports it.

        Args:
            path: The path to match against the routes.

        Returns:
            The first matching route, or None if no match is found.
        """
        path = "/" + path.removeprefix("/").removesuffix("/")
        if path == "/index":
            path = "/"
        for regex, original_route in regexed_routes:
            if regex.fullmatch(path):
                return original_route
        return None

    return get_route
