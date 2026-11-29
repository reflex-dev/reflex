Add the overlays and the disclosure components to `rx.ui`: `tabs`, `accordion`, `dialog`, `alert_dialog`, `drawer`, `popover`, `tooltip`, `hover_card`, `dropdown_menu` (also `menu`) and `context_menu`, with the members of each namespace. Each takes the arguments of the component of the same name in `rx` and looks the same. Tabs are buttons and panels the server renders in the state they start in; a small script selects a tab on a press, on the focus and with the arrow keys. An item of an accordion is a native `details`, so it opens and closes before JavaScript loads. A dialog, an alert dialog and a drawer are a native modal `dialog`: the browser puts it over the page, makes the page behind it inert, moves the focus in and gives it back, and what the dialog holds is in the page the server sends.

A button whose popup is open has the look Radix Themes gives it (`[data-state='open']`), which `rx.ui.button` did not have.

`rx.ui.drawer` slides in from an edge of the page and is closed by Escape, by a press beside its panel and by its close button. It is not dragged, so `snap_points` and the other props that describe the drag of `rx.drawer` do nothing.

`rx.ui.popover` is a native popover placed beside its trigger by CSS anchor positioning: the browser opens and closes it without JavaScript. It is not modal, and closes when the focus leaves it.

`rx.ui.tooltip` always describes its child to assistive technology, shown or not, and has no arrow.

`rx.ui.hover_card` opens under the pointer and with the focus of the keyboard after the delays of its root, and the links inside it can be reached with Tab.

`rx.ui.dropdown_menu` and `rx.ui.context_menu` are a native popover with the roles `menu`, `menuitem` and `menuitemcheckbox`: a small script moves through the items with the arrow keys, Home, End and typing, opens sub-menus with the pointer and the right arrow, and closes the menu on a choice with the focus back on the trigger. A context menu opens at the pointer, and for the context-menu key and Shift+F10. The menu of a dropdown opens without JavaScript.
