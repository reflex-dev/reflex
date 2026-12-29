"""Registration digests for dynamically constructed pages."""

import dataclasses

import reflex as rx
from reflex.app import UnevaluatedPage
from reflex.compiler import fingerprint


def _digest(component) -> str:
    """Fingerprint a single registration.

    Args:
        component: Callable used as a page.

    Returns:
        The page registration digest.
    """
    page = UnevaluatedPage(component=component, route="index")
    return fingerprint.registration_digests([page])[page.route]


def _factory(label):
    """Capture a value in a page closure.

    Args:
        label: Content to capture.

    Returns:
        A page registered by the entrypoint.
    """
    return lambda: rx.el.p(str(label))


def test_closure_values_are_registration_inputs():
    """A factory argument can change without changing the factory module."""
    assert _digest(_factory("old")) == _digest(_factory("old"))
    assert _digest(_factory("old")) != _digest(_factory("new"))
    assert _digest(_factory(["old"])) != _digest(_factory(("old",)))
    assert _digest(_factory({1: "old"})) != _digest(_factory({"1": "old"}))


def test_defaults_are_registration_inputs():
    """Function defaults, including keyword-only defaults, can change independently."""

    def page(label="old", *, suffix="!"):
        return rx.el.p(label + suffix)

    old = _digest(page)
    page.__defaults__ = ("new",)
    new = _digest(page)
    assert old != new
    page.__kwdefaults__ = {"suffix": "?"}
    assert new != _digest(page)


def test_lambdas_with_same_qualname():
    """Lambdas in registrations can differ even without any captured cells."""
    assert _digest(lambda: rx.el.p("a")) != _digest(lambda: rx.el.p("b"))


def test_bound_method_tracks_receiver():
    """Pages bound to different records need distinct fingerprints."""

    @dataclasses.dataclass
    class Record:
        label: str

        def page(self):
            return rx.el.p(self.label)

    assert _digest(Record("x").page) == _digest(Record("x").page)
    assert _digest(Record("x").page) != _digest(Record("y").page)


def test_opaque_and_cyclic_inputs_disable_reuse():
    """Never trust repr or fail compilation when a registration can't be hashed."""
    cycle = []
    cycle.append(cycle)
    for label in [object(), cycle]:
        page = _factory(label)
        assert _digest(page) != _digest(page)
