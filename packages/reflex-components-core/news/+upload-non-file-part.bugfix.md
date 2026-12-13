A buffered upload whose `files` part is a plain form field instead of a file is now answered with a 400, not a 500 with a traceback that logged the content of the field.
