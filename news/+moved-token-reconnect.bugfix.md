With Redis, a tab whose token another worker claimed now reconnects on its next event and gets a token of its own, instead of staying connected while the backend ignores its events.
