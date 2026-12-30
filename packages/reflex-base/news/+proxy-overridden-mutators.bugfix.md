Calling a list, dict or set method that a subclass overrides, such as `Counter.update` on an empty counter or `append` on a SQLAlchemy `MutableList`, no longer raises a `TypeError` on a state var.
