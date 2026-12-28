"""Custom Exceptions."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from reflex_base.vars import Var


class ReflexError(Exception):
    """Base exception for all Reflex exceptions."""


class ConfigError(ReflexError):
    """Custom exception for config related errors."""


class InvalidPluginConfigError(ConfigError):
    """Raised when ``Config.plugins`` contains a plugin that could not be loaded."""


class InvalidStateManagerModeError(ReflexError, ValueError):
    """Raised when an invalid state manager mode is provided."""


class ReflexRuntimeError(ReflexError, RuntimeError):
    """Custom RuntimeError for Reflex."""


class SessionAuthorizationError(ReflexError, PermissionError):
    """Raised when a browser session does not own the requested client state."""


class AdminDashRemovedError(ReflexRuntimeError):
    """Raised when an app uses the removed starlette-admin integration."""

    def __init__(self) -> None:
        """Initialize the exception with a link to the migration guide."""
        super().__init__(
            "The built-in admin dashboard (rx.AdminDash, rx.App(admin_dash=...)) was "
            "removed. Mount starlette-admin yourself with api_transformer: "
            "https://reflex.dev/docs/database/admin-dashboard/"
        )


class UploadTypeError(ReflexError, TypeError):
    """Custom TypeError for upload related errors."""


class EnvVarValueError(ReflexError, ValueError):
    """Custom ValueError raised when unable to convert env var to expected type."""


class ComponentTypeError(ReflexError, TypeError):
    """Custom TypeError for component related errors."""


class ChildrenTypeError(ComponentTypeError):
    """Raised when the children prop of a component is not a valid type."""

    def __init__(self, component: str, child: Any, child_type_name: str | None = None):
        """Initialize the exception.

        Args:
            component: The name of the component.
            child: The child that caused the error.
            child_type_name: Optional override for the reported child type name.
        """
        type_name = type(child).__name__ if child_type_name is None else child_type_name
        super().__init__(
            f"Component {component} received child of type {type_name}. "
            "Accepted types are other components, state vars, or primitive Python types (dict excluded)."
        )


class EventHandlerTypeError(ReflexError, TypeError):
    """Custom TypeError for event handler related errors."""


class EventHandlerValueError(ReflexError, ValueError):
    """Custom ValueError for event handler related errors."""


class StateValueError(ReflexError, ValueError):
    """Custom ValueError for state related errors."""


class VarNameError(ReflexError, NameError):
    """Custom NameError for when a state var has been shadowed by a substate var."""


class VarTypeError(ReflexError, TypeError):
    """Custom TypeError for var related errors."""


class BackendVarFormatError(VarTypeError):
    """Raised when a field with no frontend var, such as a backend var, is used where a frontend var is needed."""


class VarValueError(ReflexError, ValueError):
    """Custom ValueError for var related errors."""


class VarAttributeError(ReflexError, AttributeError):
    """Custom AttributeError for var related errors."""


class UntypedVarError(ReflexError, TypeError):
    """Custom TypeError for untyped var errors."""

    def __init__(self, var: Var, action: str, doc_link: str = ""):
        """Create an UntypedVarError from a var.

        Args:
            var: The var.
            action: The action that caused the error.
            doc_link: The link to the documentation.
        """
        var_data = var._get_all_var_data()
        is_state_var = (
            var_data
            and var_data.state
            and var_data.field_name
            and var_data.state + "." + var_data.field_name == str(var)
        )
        super().__init__(
            f"Cannot {action} on untyped var '{var!s}' of type '{var._var_type!s}'."
            + (
                " Please add a type annotation to the var in the state class."
                if is_state_var
                else " You can call the var's .to(desired_type) method to convert it to the desired type."
            )
            + (f" See {doc_link}" if doc_link else "")
        )


class UntypedComputedVarError(ReflexError, TypeError):
    """Custom TypeError for untyped computed var errors."""

    def __init__(self, var_name: str):
        """Initialize the UntypedComputedVarError.

        Args:
            var_name: The name of the computed var.
        """
        super().__init__(f"Computed var '{var_name}' must have a type annotation.")


class ComputedVarSignatureError(ReflexError, TypeError):
    """Custom TypeError for computed var signature errors."""

    def __init__(self, var_name: str, signature: str):
        """Initialize the ComputedVarSignatureError.

        Args:
            var_name: The name of the var.
            signature: The invalid signature.
        """
        super().__init__(f"Computed var `{var_name}{signature}` cannot take arguments.")


class MissingAnnotationError(ReflexError, TypeError):
    """Custom TypeError for missing annotations."""

    def __init__(self, var_name: str):
        """Initialize the MissingAnnotationError.

        Args:
            var_name: The name of the var.
        """
        super().__init__(f"Var '{var_name}' must have a type annotation.")


class UploadValueError(ReflexError, ValueError):
    """Custom ValueError for upload related errors."""


class PageValueError(ReflexError, ValueError):
    """Custom ValueError for page related errors."""


class RouteValueError(ReflexError, ValueError):
    """Custom ValueError for route related errors."""


class VarOperationTypeError(ReflexError, TypeError):
    """Custom TypeError for when unsupported operations are performed on vars."""


class VarDependencyError(ReflexError, ValueError):
    """Custom ValueError for when a var depends on a non-existent var."""


class InvalidStylePropError(ReflexError, TypeError):
    """Custom Type Error when style props have invalid values."""


class ImmutableStateError(ReflexError):
    """Raised when a background task attempts to modify state outside of context."""


class LockExpiredError(ReflexError):
    """Raised when the state lock expires while an event is being processed."""


class MatchTypeError(ReflexError, TypeError):
    """Raised when the return types of match cases are different."""


class EventHandlerArgTypeMismatchError(ReflexError, TypeError):
    """Raised when the annotations of args accepted by an EventHandler differs from the spec of the event trigger."""


class EventFnArgMismatchError(ReflexError, TypeError):
    """Raised when the number of args required by an event handler is more than provided by the event trigger."""


class DynamicRouteArgShadowsStateVarError(ReflexError, NameError):
    """Raised when a dynamic route arg shadows a state var."""


class ComputedVarShadowsStateVarError(ReflexError, NameError):
    """Raised when a computed var shadows a state var."""


class ComputedVarShadowsBaseVarsError(ReflexError, NameError):
    """Raised when a computed var shadows a base var."""


class MixinVarNameConflictError(ReflexError, NameError):
    """Raised when two mixins that do not inherit from one another declare the same var."""


class _BaseVarShadowsInheritedVarError(ReflexError, NameError):
    """Deprecated: nothing raises it, as a substate may redeclare an inherited var."""


class EventHandlerShadowsBuiltInStateMethodError(ReflexError, NameError):
    """Raised when an event handler shadows a built-in state method."""


class GeneratedCodeHasNoFunctionDefsError(ReflexError):
    """Raised when refactored code generated with flexgen has no functions defined."""


class PrimitiveUnserializableToJSONError(ReflexError, ValueError):
    """Raised when a primitive type is unserializable to JSON. Usually with NaN and Infinity."""


class InvalidLifespanTaskTypeError(ReflexError, TypeError):
    """Raised when an invalid task type is registered as a lifespan task."""


class DynamicComponentMissingLibraryError(ReflexError, ValueError):
    """Raised when a dynamic component is missing a library."""


class SetUndefinedStateVarError(ReflexError, AttributeError):
    """Raised when setting the value of a var without first declaring it."""


class StateSchemaMismatchError(ReflexError, TypeError):
    """Raised when the serialized schema of a state class does not match the current schema."""


class EnvironmentVarValueError(ReflexError, ValueError):
    """Raised when an environment variable is set to an invalid value."""


class DynamicComponentInvalidSignatureError(ReflexError, TypeError):
    """Raised when a dynamic component has an invalid signature."""


class InvalidPropValueError(ReflexError):
    """Raised when a prop value is invalid."""


class StateTooLargeError(ReflexError):
    """Raised when the state is too large to be serialized."""


class StateSerializationError(ReflexError):
    """Raised when the state cannot be serialized."""


class StateMismatchError(ReflexError, ValueError):
    """Raised when the state retrieved does not match the expected state."""


class SystemPackageMissingError(ReflexError):
    """Raised when a system package is missing."""

    def __init__(self, package: str):
        """Initialize the SystemPackageMissingError.

        Args:
            package: The missing package.
        """
        from reflex_base.constants.base import IS_MACOS

        extra = (
            f" You can do so by running 'brew install {package}'." if IS_MACOS else ""
        )
        super().__init__(
            f"System package '{package}' is missing."
            f" Please install it through your system package manager.{extra}"
        )


class EventDeserializationError(ReflexError, ValueError):
    """Raised when an event cannot be deserialized."""


class InvalidLockWarningThresholdError(ReflexError):
    """Raised when an invalid lock warning threshold is provided."""


class UnretrievableVarValueError(ReflexError):
    """Raised when the value of a var is not retrievable."""


class HybridPropertyError(ReflexError):
    """Raised when a hybrid property is misused while building its frontend var."""


class ClientStateConflictError(ReflexError, ValueError):
    """Raised when one client state name is declared with two different defaults."""


class BrowserScriptError(ReflexError):
    """Raised when JavaScript the backend awaits throws in the browser.

    The JavaScript error's name is not mapped to a Python exception type: a
    JavaScript ``TypeError`` is not a Python ``TypeError``.
    """

    def __init__(self, name: str, message: str, stack: str = ""):
        """Create the error from the JavaScript error the browser reported.

        Args:
            name: The JavaScript error's name, such as ``TypeError``; empty
                when the backend, not the browser, found the error.
            message: Its message.
            stack: Its stack trace, if the browser had one.
        """
        # All three are the args, so the error survives pickling.
        super().__init__(name, message, stack)
        self.name = name
        self.message = message
        self.stack = stack

    def __str__(self) -> str:
        """Format the error like the browser console does.

        Returns:
            ``name: message``, or the message alone when there is no name.
        """
        return f"{self.name}: {self.message}" if self.name else self.message


class BrowserResultSerializationError(BrowserScriptError):
    """Raised when the result of an awaited browser call cannot reach the backend.

    The value is not one JSON can carry, or the backend cannot read the JSON
    the browser sent.
    """


class BrowserDisconnectedError(ReflexError, ConnectionError):
    """Raised when the tab an awaited browser call runs in is not connected."""


def __getattr__(name: str) -> Any:
    """Resolve the deprecated exception names, warning on use.

    Args:
        name: The module attribute being requested.

    Returns:
        The deprecated exception.

    Raises:
        AttributeError: If the module does not define the requested attribute.
    """
    if name == "BaseVarShadowsInheritedVarError":
        from reflex_base.utils import console

        console.deprecate(
            feature_name="BaseVarShadowsInheritedVarError",
            reason="Nothing raises it: a substate may redeclare an inherited var.",
            deprecation_version="0.12.0",
            removal_version="1.0",
        )
        return _BaseVarShadowsInheritedVarError
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
