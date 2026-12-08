import reflex as rx

from renme.renme import State
from ..renme import State as S2
import renme.renme as appmod


def about_page():
    return rx.text("about", State.n, S2.n, appmod.State.n)
