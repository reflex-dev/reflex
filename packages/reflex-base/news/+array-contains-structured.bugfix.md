`contains` on a list or tuple Var now finds tuples, lists and dicts by value, as Python's `in` does. It used to be false for them even when the item was in the list.
