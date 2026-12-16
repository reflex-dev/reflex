# Other Methods

Use these methods on a state instance inside Python handlers.

| Method | Effect |
| --- | --- |
| `self.reset()` | Restore defaults for this state and its substates while keeping router data. |
| `self.get_value("items")` | Read the raw value of a field named `items` for serialization. Changes made through this value bypass tracking. |
| `self.dict()` | Return a dictionary of state values and substates. Reflex uses it during page hydration. |

## Special Attributes

- `dirty_vars`: a set of all Var names that have been modified since the last
  time the state was sent to the client. This is used internally to determine
  which Vars need to be sent to the client after processing an event.
