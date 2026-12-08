import reflex as rx

from newname.newname import State
from ..newname import State as S2
import newname.newname as appmod


def about_page():
    return rx.text("about", State.n, S2.n, appmod.State.n)
