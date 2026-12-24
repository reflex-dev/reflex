State tracking now distinguishes substates loaded from storage from those whose defaults were only read during hydration. This lets Reflex avoid creating records for unused pages on reconnect.
