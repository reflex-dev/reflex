An event that names no registered handler now closes its connection, as other malformed events do, instead of logging an error with a traceback for each one while the connection stays open.
