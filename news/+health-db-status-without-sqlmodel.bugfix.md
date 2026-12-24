The `/_health` endpoint checks the database when SQLAlchemy is installed without SQLModel, instead of failing with an `ImportError` that asks to install `reflex[db]`.
