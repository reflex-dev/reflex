"""Integration tests for rx.toast action and cancel buttons and toast titles.

Regression coverage for the frontend ``ReferenceError: queueEvents is not
defined`` that fired when clicking a toast action/cancel button whose
``on_click`` was queued via a toast triggered directly from a frontend event,
and for a toast losing its title when shown again with the same id.

Also covers when the toaster is bundled at all: an app that sends a toast gets
it, and an app that sends none shows a toast it did not expect as a plain notice.
"""

import re
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness, AppHarnessProd
from tests.integration.utils import built_scripts, libraries_in_scripts, record_scripts


def ToastApp():
    """App firing toasts with action/cancel buttons or titles from frontend and backend."""
    import reflex as rx

    class ToastActionState(rx.State):
        undone: int = 0
        dismissed: int = 0
        upload_id: str = "callback-upload"
        upload_count: int = 0
        uploaded: rx.Field[list[str]] = rx.field([])
        titled_count: int = 0
        saved_text: str = "Var saved"
        saved_again_text: str = "Var saved again"

        @rx.event
        async def handle_upload(self, uploads: list[rx.UploadFile]):
            """Record the names and contents received by an upload callback.

            Args:
                uploads: Uploaded files received by the backend.
            """
            self.uploaded = [
                f"{upload.name}:{(await upload.read()).decode()}" for upload in uploads
            ]
            self.upload_count += 1

        @rx.event
        def backend_upload_toast(self):
            """Offer upload actions from a serialized backend toast.

            Yields:
                A toast with upload action and cancel buttons.
            """
            upload_event = ToastActionState.handle_upload(
                rx.upload_files(upload_id=self.upload_id)  # pyright: ignore [reportArgumentType]
            )
            yield rx.toast(
                "Upload from backend toast",
                action={"label": "UploadAction", "on_click": upload_event},
                cancel={"label": "UploadCancel", "on_click": upload_event},
                duration=30000,
            )

        @rx.event
        def backend_upload_script(self):
            """Upload selected files from a serialized script callback.

            Yields:
                A script event with an upload callback.
            """
            yield rx.call_script(
                "1",
                callback=lambda _: ToastActionState.handle_upload(
                    rx.upload_files(upload_id=self.upload_id)  # pyright: ignore [reportArgumentType]
                ),
            )

        @rx.event
        def backend_titled_toast(self):
            """Show a titled toast that every call updates through the same id.

            Yields:
                A toast with a title, a description and a fixed id.
            """
            self.titled_count += 1
            yield rx.toast(
                title=f"Backend saved {self.titled_count}",
                description=f"Backend save {self.titled_count}",
                id="backend-titled-toast",
                duration=30000,
            )

        @rx.event
        def undo(self):
            self.undone += 1

        @rx.event
        def dismiss(self):
            self.dismissed += 1

        @rx.event
        def backend_toast(self):
            yield rx.toast(
                "Backend toast",
                action={"label": "BackendUndo", "on_click": ToastActionState.undo},
                duration=30000,
            )

    @rx.page("/")
    def index():
        return rx.box(
            rx.input(
                value=ToastActionState.router.session.client_token,
                read_only=True,
                id="token",
            ),
            rx.button(
                "Show Toast",
                on_click=rx.toast(
                    "Frontend toast",
                    action={"label": "Undo", "on_click": ToastActionState.undo},
                    cancel={
                        "label": "Dismiss",
                        "on_click": ToastActionState.dismiss,
                    },
                    duration=30000,
                ),
                id="show-toast",
            ),
            rx.button(
                "Backend Toast",
                on_click=ToastActionState.backend_toast,
                id="show-backend-toast",
            ),
            rx.button(
                "First Titled Toast",
                on_click=rx.toast(
                    title="Saved",
                    description="First save",
                    id="titled-toast",
                    duration=30000,
                ),
                id="first-titled-toast",
            ),
            rx.button(
                "Second Titled Toast",
                on_click=rx.toast(
                    title="Saved again",
                    description="Second save",
                    id="titled-toast",
                    duration=30000,
                ),
                id="second-titled-toast",
            ),
            rx.button(
                "First Var Toast",
                on_click=rx.toast(
                    ToastActionState.saved_text,
                    description="First var save",
                    id="var-toast",
                    duration=30000,
                ),
                id="first-var-toast",
            ),
            rx.button(
                "Second Var Toast",
                on_click=rx.toast(
                    ToastActionState.saved_again_text,
                    description="Second var save",
                    id="var-toast",
                    duration=30000,
                ),
                id="second-var-toast",
            ),
            rx.button(
                "Backend Titled Toast",
                on_click=ToastActionState.backend_titled_toast,
                id="backend-titled-toast",
            ),
            rx.text(ToastActionState.undone, id="undone"),
            rx.text(ToastActionState.dismissed, id="dismissed"),
            rx.upload(id="callback-upload"),
            rx.upload(id="other-upload"),
            rx.text(
                rx.selected_files("callback-upload").to_string(), id="selected-upload"
            ),
            rx.text(ToastActionState.uploaded.to_string(), id="uploaded"),
            rx.text(ToastActionState.upload_count, id="upload-count"),
            rx.button(
                "Upload Toast",
                id="upload-toast",
                on_click=rx.toast(
                    "Upload from frontend toast",
                    action={
                        "label": "UploadAction",
                        "on_click": ToastActionState.handle_upload(
                            rx.upload_files(upload_id="callback-upload")  # pyright: ignore [reportArgumentType]
                        ),
                    },
                    cancel={
                        "label": "UploadCancel",
                        "on_click": ToastActionState.handle_upload(
                            rx.upload_files(upload_id="callback-upload")  # pyright: ignore [reportArgumentType]
                        ),
                    },
                    duration=30000,
                ),
            ),
            rx.button(
                "Backend Upload Toast",
                id="backend-upload-toast",
                on_click=ToastActionState.backend_upload_toast,
            ),
            rx.button(
                "Script Upload",
                id="script-upload",
                on_click=rx.call_script(
                    "1",
                    callback=lambda _: ToastActionState.handle_upload(
                        rx.upload_files(upload_id="callback-upload")  # pyright: ignore [reportArgumentType]
                    ),
                ),
            ),
            rx.button(
                "Backend Script Upload",
                id="backend-script-upload",
                on_click=ToastActionState.backend_upload_script,
            ),
            rx.button(
                "Direct Upload",
                id="direct-upload",
                on_click=ToastActionState.handle_upload(
                    rx.upload_files(upload_id="callback-upload")  # pyright: ignore [reportArgumentType]
                ),
            ),
            rx.button(
                "Clear Selection",
                id="clear-selection",
                on_click=rx.clear_selected_files("callback-upload"),
            ),
        )

    app = rx.App()  # noqa: F841


@pytest.fixture(scope="module")
def toast_app(
    app_harness_env: type[AppHarness], tmp_path_factory
) -> Generator[AppHarness, None, None]:
    """Start ToastApp in dev or prod mode via AppHarness.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        Running AppHarness instance.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("toast_app"),
        app_source=ToastApp,
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


def test_toast_action_buttons_queue_events(toast_app: AppHarness, page: Page):
    """Toast action/cancel buttons trigger their on_click state events.

    Args:
        toast_app: AppHarness running the test app.
        page: Playwright page.
    """
    assert toast_app.frontend_url is not None

    page_errors: list[str] = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))

    page.goto(toast_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")

    # Toast fired from a frontend event trigger: action button.
    page.locator("#show-toast").click()
    toast = page.locator("[data-sonner-toast]")
    expect(toast).to_be_visible()
    toast.get_by_role("button", name="Undo").click()
    expect(page.locator("#undone")).to_have_text("1")
    expect(toast).not_to_be_visible()

    # Toast fired from a frontend event trigger: cancel button.
    page.locator("#show-toast").click()
    expect(toast).to_be_visible()
    toast.get_by_role("button", name="Dismiss").click()
    expect(page.locator("#dismissed")).to_have_text("1")
    expect(toast).not_to_be_visible()

    # Toast yielded from a backend event handler: action button.
    page.locator("#show-backend-toast").click()
    expect(toast).to_be_visible()
    toast.get_by_role("button", name="BackendUndo").click()
    expect(page.locator("#undone")).to_have_text("2")

    assert not page_errors, f"Frontend raised unexpected errors: {page_errors}"


@pytest.mark.parametrize(
    ("first", "second", "titles", "descriptions"),
    [
        (
            "first-titled-toast",
            "second-titled-toast",
            ("Saved", "Saved again"),
            ("First save", "Second save"),
        ),
        (
            "first-var-toast",
            "second-var-toast",
            ("Var saved", "Var saved again"),
            ("First var save", "Second var save"),
        ),
        (
            "backend-titled-toast",
            "backend-titled-toast",
            ("Backend saved 1", "Backend saved 2"),
            ("Backend save 1", "Backend save 2"),
        ),
    ],
    ids=["frontend", "var-message", "backend"],
)
def test_toast_with_same_id_shows_new_title(
    toast_app: AppHarness,
    page: Page,
    first: str,
    second: str,
    titles: tuple[str, str],
    descriptions: tuple[str, str],
):
    """A toast shown again with the same id updates in place and shows its new title.

    Args:
        toast_app: AppHarness running the test app.
        page: Playwright page.
        first: ID of the button that shows the toast.
        second: ID of the button that shows it again with the same toast id.
        titles: The title of the first and the second toast.
        descriptions: The description of the first and the second toast.
    """
    assert toast_app.frontend_url is not None
    page_errors: list[str] = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    page.goto(toast_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")

    # A connection toast can show at the same time, so this case's toast is
    # picked by its descriptions.
    toast = page.locator("[data-sonner-toast]").filter(
        has=page.locator(
            "[data-description]",
            has_text=re.compile("|".join(map(re.escape, descriptions))),
        )
    )
    for trigger, title, description in zip(
        (first, second), titles, descriptions, strict=True
    ):
        page.locator(f"#{trigger}").click()
        # Wait for this toast's description, so the title is read after the update.
        expect(toast.locator("[data-description]")).to_have_text(description)
        expect(toast).to_have_count(1)
        expect(toast.locator("[data-title]")).to_have_text(title)
    assert not page_errors, f"Frontend raised unexpected errors: {page_errors}"


@pytest.mark.parametrize(
    ("trigger", "action"),
    [
        ("upload-toast", "UploadAction"),
        ("upload-toast", "UploadCancel"),
        ("backend-upload-toast", "UploadAction"),
        ("backend-upload-toast", "UploadCancel"),
        ("script-upload", None),
        ("backend-script-upload", None),
        ("direct-upload", None),
    ],
)
def test_upload_callbacks(
    toast_app: AppHarness, page: Page, trigger: str, action: str | None
):
    """Upload the current selection through callbacks outside the upload component.

    Args:
        toast_app: AppHarness running the test app.
        page: Playwright page.
        trigger: ID of the button that creates the callback.
        action: Toast action to click, if applicable.
    """
    assert toast_app.frontend_url is not None
    page_errors: list[str] = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    page.goto(toast_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")

    page.locator('#other-upload input[type="file"]').set_input_files({
        "name": "other.txt",
        "mimeType": "text/plain",
        "buffer": b"other",
    })
    selected = page.locator('#callback-upload input[type="file"]')
    selected.set_input_files({
        "name": "before.txt",
        "mimeType": "text/plain",
        "buffer": b"before",
    })
    expect(page.locator("#selected-upload")).to_contain_text("before.txt")

    if action is not None:
        page.locator(f"#{trigger}").click()
        expect(page.get_by_role("button", name=action, exact=True)).to_be_visible()

    # A callback kept by a toast must read the selection when it is clicked.
    selected.set_input_files({
        "name": "current.txt",
        "mimeType": "text/plain",
        "buffer": b"current",
    })
    expect(page.locator("#selected-upload")).to_contain_text("current.txt")
    with page.expect_response(
        lambda response: (
            response.request.method == "POST" and response.url.endswith("/_upload")
        )
    ) as response:
        if action is not None:
            page.get_by_role("button", name=action, exact=True).click()
        else:
            page.locator(f"#{trigger}").click()
    assert response.value.ok
    expect(page.locator("#upload-count")).to_have_text("1")
    expect(page.locator("#uploaded")).to_have_text('["current.txt:current"]')

    page.locator("#clear-selection").click()
    expect(page.locator("#selected-upload")).to_have_text("[]")
    if action is not None:
        # The clicked toast leaves with an animation; on a loaded runner it can
        # still be on the page when the next one opens, and two buttons match.
        expect(page.get_by_role("button", name=action, exact=True)).to_have_count(0)
    page.locator(f"#{trigger}").click()
    if action is not None:
        page.get_by_role("button", name=action, exact=True).click()
    expect(page.locator("#upload-count")).to_have_text("2")
    expect(page.locator("#uploaded")).to_have_text("[]")
    assert not page_errors, f"Frontend raised unexpected errors: {page_errors}"


def test_app_that_sends_toasts_bundles_the_toaster(toast_app: AppHarness, page: Page):
    """An app with a toast call loads the toaster with the page.

    Args:
        toast_app: AppHarness running the test app.
        page: Playwright page.
    """
    assert toast_app.frontend_url is not None
    scripts = record_scripts(page)
    page.goto(toast_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")

    with_toaster = {"socket.io": True, "universal-cookie": True, "sonner": True}
    assert libraries_in_scripts(scripts) == with_toaster
    if isinstance(toast_app, AppHarnessProd):
        assert libraries_in_scripts(built_scripts(toast_app)) == with_toaster


def NoToastApp():
    """App with state whose code names no toast, and sends one all the same."""
    import reflex as rx

    class NoToastState(rx.State):
        count: int = 0

        @rx.event
        def increment(self):
            self.count += 1

        @rx.event
        def surprise(self):
            """Send a toast through a name the compiler cannot read.

            Returns:
                A warning toast.
            """
            send = getattr(rx, "to" + "ast")
            return send.warning("Surprise", description="Sent anyway", duration=30000)

    def index():
        return rx.el.div(
            rx.el.input(
                value=NoToastState.router.session.client_token,
                read_only=True,
                id="token",
            ),
            rx.el.button(
                NoToastState.count, id="count", on_click=NoToastState.increment
            ),
            rx.el.button("Surprise", id="surprise", on_click=NoToastState.surprise),
        )

    app = rx.App()
    app.add_page(index)


@pytest.fixture(scope="module")
def no_toast_app(
    app_harness_env: type[AppHarness], tmp_path_factory
) -> Generator[AppHarness, None, None]:
    """Start NoToastApp in dev or prod mode via AppHarness.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        Running AppHarness instance.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("no_toast_app"),
        app_source=NoToastApp,
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


def test_app_that_sends_no_toast_leaves_the_toaster_out(
    no_toast_app: AppHarness, page: Page
):
    """Handlers work without the toaster, and an unexpected toast shows plainly.

    Args:
        no_toast_app: AppHarness running the test app.
        page: Playwright page.
    """
    assert no_toast_app.frontend_url is not None
    page_errors: list[str] = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    scripts = record_scripts(page)

    page.goto(no_toast_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")
    page.locator("#count").click()
    expect(page.locator("#count")).to_have_text("1")

    # The state runtime is loaded, the toaster is not.
    without_toaster = {"socket.io": True, "universal-cookie": True, "sonner": False}
    assert libraries_in_scripts(scripts) == without_toaster
    if isinstance(no_toast_app, AppHarnessProd):
        assert libraries_in_scripts(built_scripts(no_toast_app)) == without_toaster

    page.locator("#surprise").click()
    notice = page.locator("#reflex-plain-toasts-bottom-right > [role=status]")
    expect(notice.locator("div")).to_have_text(["Surprise", "Sent anyway"])
    expect(page.locator("[data-sonner-toast]")).to_have_count(0)
    assert page_errors == []


def InlineToastInDialogApp():
    """Place explicit, theme-styled toast providers in pages, tables and dialogs."""
    from typing import Literal

    import reflex as rx

    class ThemeState(rx.State):
        appearance: Literal["dark-theme", "light"] = "dark-theme"

        @rx.event
        def toggle_appearance(self):
            """Switch the appearance around the provider's theme to light."""
            self.appearance = "light"

    def themed_provider(**props) -> rx.Component:
        """Place a provider styled with the accent color beside a matching swatch.

        Args:
            **props: Extra props for the provider.

        Returns:
            The swatch, the provider and a button showing a toast.
        """
        return rx.fragment(
            rx.box(id="accent-swatch", background=rx.color("accent", 3)),
            rx.toast.provider(
                toast_options=rx.toast.options(  # pyright: ignore [reportCallIssue]
                    style={"background": rx.color("accent", 3)}
                ),
                **props,
            ),
            rx.button(
                "Show Page Toast",
                on_click=rx.toast("Toast from the page", duration=30000),
            ),
        )

    @rx.page("/")
    def index():
        # The provider's theme inherits its appearance from the element around it.
        return rx.el.div(
            rx.theme(
                rx.container(
                    themed_provider(alias="AppToaster"),
                    rx.button(
                        "Toggle Appearance", on_click=ThemeState.toggle_appearance
                    ),
                    rx.alert_dialog.root(
                        rx.alert_dialog.trigger(rx.button("Open Toast Dialog")),
                        rx.alert_dialog.content(
                            rx.alert_dialog.title("Toast Dialog"),
                            rx.alert_dialog.description(
                                "Check the notification in a dialog."
                            ),
                            rx.button(
                                "Show Dialog Toast",
                                on_click=rx.toast(
                                    "Toast from a dialog", duration=30000
                                ),
                            ),
                            rx.alert_dialog.cancel(rx.button("Close Toast Dialog")),
                        ),
                    ),
                ),
                accent_color="grass",
                custom_attrs={"data-testid": "provider-theme"},
            ),
            class_name=ThemeState.appearance,
        )

    @rx.page("/table")
    def table():
        return rx.table.root(
            rx.table.body(
                rx.table.row(rx.table.cell("Provider row"), rx.toast.provider())
            )
        )

    app = rx.App(toaster=None)  # noqa: F841


@pytest.fixture(scope="module")
def inline_toast_app(
    app_harness_env: type[AppHarness], tmp_path_factory
) -> Generator[AppHarness, None, None]:
    """Start the app with explicitly placed toast providers.

    Args:
        app_harness_env: Development or production application harness.
        tmp_path_factory: Factory for isolated application directories.

    Yields:
        The running application.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("inline_toast_in_dialog"),
        app_source=InlineToastInDialogApp,
    ) as harness:
        yield harness


def accent_background(page: Page) -> str:
    """Read the accent background of the swatch beside the provider.

    Args:
        page: The browser page.

    Returns:
        The swatch's computed background color, which is never transparent.
    """
    accent = page.locator("#accent-swatch").evaluate(
        "(element) => getComputedStyle(element).backgroundColor"
    )
    assert accent != "rgba(0, 0, 0, 0)"
    return accent


def test_toast_renders_above_open_alert_dialog(
    inline_toast_app: AppHarness, page: Page
):
    """An inline provider keeps its theme and shows toasts above a modal backdrop.

    Args:
        inline_toast_app: The app with the inline toast provider.
        page: The browser page.
    """
    assert inline_toast_app.frontend_url is not None
    page.goto(inline_toast_app.frontend_url)
    accent = accent_background(page)
    page.get_by_role("button", name="Open Toast Dialog").click()
    dialog = page.get_by_role("alertdialog")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Show Dialog Toast").click()

    toast = page.locator("[data-sonner-toast]").filter(has_text="Toast from a dialog")
    expect(toast).to_have_attribute("data-mounted", "true")
    expect(toast).to_have_css("background-color", accent)
    assert toast.evaluate(
        """async (element) => {
            await Promise.all(element.getAnimations().map((animation) => animation.finished));
            const bounds = element.getBoundingClientRect();
            // Include the toast in hit-testing without changing the app's modal behavior.
            const previous = element.style.pointerEvents;
            element.style.pointerEvents = "auto";
            try {
                return document.elementFromPoint(
                    bounds.left + bounds.width / 2, bounds.top + bounds.height / 2
                )?.closest("[data-sonner-toast]") === element;
            } finally {
                element.style.pointerEvents = previous;
            }
        }"""
    )
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Close Toast Dialog").click()
    expect(dialog).not_to_be_visible()


def test_inline_toast_follows_inherited_appearance(
    inline_toast_app: AppHarness, page: Page
):
    """Toasts take the ``dark-theme`` appearance their theme inherits, and follow its changes.

    Args:
        inline_toast_app: The app with the inline toast provider.
        page: The browser page.
    """
    assert inline_toast_app.frontend_url is not None
    page.goto(inline_toast_app.frontend_url)
    dark = accent_background(page)
    page.get_by_role("button", name="Show Page Toast").click()
    toast = page.locator("[data-sonner-toast]").filter(has_text="Toast from the page")
    expect(toast).to_have_css("background-color", dark)
    # Only the theme's own element carries its attributes; the portal copies none else.
    expect(page.get_by_test_id("provider-theme")).to_have_count(1)

    page.get_by_role("button", name="Toggle Appearance").click()
    expect(page.locator("#accent-swatch")).not_to_have_css("background-color", dark)
    expect(toast).to_have_css("background-color", accent_background(page))


def test_inline_toast_in_table_row_hydrates(inline_toast_app: AppHarness, page: Page):
    """A provider placed in a table row leaves valid markup that hydrates cleanly.

    Args:
        inline_toast_app: The app with the inline toast provider.
        page: The browser page.
    """
    assert inline_toast_app.frontend_url is not None
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(f"{inline_toast_app.frontend_url.rstrip('/')}/table")
    expect(page.get_by_role("region", name="Notifications alt+T")).to_be_attached()
    row = page.locator("tr").evaluate(
        "(row) => [...row.children].map((child) => child.localName)"
    )
    assert errors == []
    assert row == ["td", "template"]
