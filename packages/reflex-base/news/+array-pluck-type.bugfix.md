Type the result of `pluck` as a list of the field's values. Its items used to be typed as the whole object, so `State.users.pluck("name")[0].upper()` raised at compile time.
