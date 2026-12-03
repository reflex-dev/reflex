import reflex as rx

from dashboard.theme import SLOTS

config = rx.Config(
    app_name="dashboard",
    plugins=[
        rx.plugins.UIPlugin(
            theme=rx.ui.Theme(
                accent_color="orange",
                gray_color="sand",
                radius="small",
                panel_background="solid",
                slots=SLOTS,
            ),
        ),
        rx.plugins.SitemapPlugin(),
    ],
)
