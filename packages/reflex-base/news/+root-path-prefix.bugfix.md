Fixed `backend_path="/"` (or `frontend_path="/"`) producing double-slash paths such as `//_event` from `prepend_backend_path`/`prepend_frontend_path`; a root prefix now adds nothing.
