---
meta_description: Build Reflex dashboards and internal tools with MySQL, PostgreSQL, SQL Server, or SQLite using SQLAlchemy models, database sessions, and migrations.
---

# Database Overview

Store records in **MySQL, PostgreSQL, SQL Server, or SQLite** and display them in a Reflex app. Define a [SQLAlchemy](https://docs.sqlalchemy.org/en/20/) model, query it in a Python event handler, then assign the results to state so your components can render them.

````md guide-cards database terminal
[Define a table](/docs/database/tables/)

Map a Python class to a table of users.

[Query records](/docs/database/queries/)

Read and update rows with an async session.
````

## Key takeaways

- Define tables as SQLAlchemy models on a shared dataclass-mapped base. Reflex serializes those models, so they can be stored in state and rendered directly.
- Create one async engine and one async session factory for the app, and open a short-lived session inside each event handler that reads or writes the database. Blocking database calls in an event handler stall every other event the server is handling.
- Configure the database URL and install the driver for your chosen database. Check dialect-specific types, queries, and migrations when switching databases.
- Manage schema changes with the `reflex db` migration commands, which find the app's model bases; register bases with Reflex only to limit which ones they manage.
- Use ordinary Python clients or REST APIs for external data sources such as Airtable, Databricks, and Snowflake.

## Supported databases

| Database | Connection approach | Typical use |
| --- | --- | --- |
| MySQL | SQLAlchemy dialect and a MySQL DBAPI driver | Apps connected to an existing MySQL database |
| PostgreSQL | SQLAlchemy dialect and a PostgreSQL DBAPI driver | Production apps with a shared relational database |
| SQL Server | SQLAlchemy MSSQL dialect and a compatible driver | Apps connected to Microsoft SQL Server |
| SQLite | Local database file | Local development and small applications |

```md alert info
# Using NoSQL Databases

If you are using a NoSQL database (e.g. MongoDB), you can work with it in Reflex by installing the appropriate Python client library. In this case, Reflex will not provide any ORM features.
```

## Installation

Install SQLAlchemy together with the DBAPI drivers for your database. The `db`
extra installs SQLAlchemy, [Alembic](https://alembic.sqlalchemy.org/en/latest/),
which the `reflex db` migration commands use, and `aiosqlite`:

```bash
pip install "reflex[db]"
```

Event handlers query the database through an async driver, and the `reflex db`
migration commands use a sync one. For SQLite, that is all you need: `aiosqlite`
is the async driver, and Python's built-in `sqlite3` is the sync one.

For PostgreSQL, `psycopg` (psycopg3) is both the sync and the async driver:

```bash
pip install "psycopg[binary]"
```

Other databases need one driver of each kind, with a matching URL scheme:

| Database | Sync driver for `db_url` | Async driver for `async_db_url` |
| --- | --- | --- |
| SQLite | built-in `sqlite3`, `sqlite://` | `aiosqlite`, `sqlite+aiosqlite://` |
| PostgreSQL | `psycopg`, `postgresql+psycopg://` | `psycopg`, `postgresql+psycopg://` |
| MySQL | `pymysql`, `mysql+pymysql://` | `asyncmy` or `aiomysql`, `mysql+asyncmy://` or `mysql+aiomysql://` |
| SQL Server | `pyodbc`, `mssql+pyodbc://` | `aioodbc`, `mssql+aioodbc://` |

See the [SQLAlchemy dialect docs](https://docs.sqlalchemy.org/en/20/dialects/)
for the options of each driver.

## Connecting

Set both database URLs in `rxconfig.py`. They point at the same database:
`db_url` uses the sync driver for the `reflex db` migration commands, and
`async_db_url` uses the async driver for the app. The app reads them back
through `rx.config.get_config()`, so the URLs live in one place.

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    db_url="sqlite:///reflex.db",
    async_db_url="sqlite+aiosqlite:///reflex.db",
)
```

With PostgreSQL and psycopg, both URLs can use the same
`postgresql+psycopg://...` scheme. For more examples of database URLs, see the
[SQLAlchemy docs](https://docs.sqlalchemy.org/en/20/core/engines.html#backend-specific-urls).

Create the async engine and a session factory once, in a module the rest of the
app imports. `expire_on_commit=False` keeps the attributes of committed objects
readable after the session closes, which is what lets them be stored in state.

```python
# my_app/db.py
import reflex as rx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

engine = create_async_engine(rx.config.get_config().async_db_url)
Session = async_sessionmaker(engine, expire_on_commit=False)
```

```md alert warning
# Use the async session in event handlers

Event handlers run on the server's event loop. A blocking database call made
with SQLAlchemy's sync `Session` holds up every other event the server is
processing until the query returns. Use the sync `Session` and `create_engine`
only outside event handlers, such as in scripts, tests, and data imports.
```

## Tables

Define a base class with `MappedAsDataclass` and `DeclarativeBase`, and make
each table a subclass of it. The dataclass mapping gives every model a
keyword-argument constructor and lets Reflex serialize instances into state
without extra code.

```python
# my_app/models.py
import reflex as rx
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column


class Base(MappedAsDataclass, DeclarativeBase):
    """Base class for the app's tables."""


class User(Base):
    __tablename__ = "user"

    id: Mapped[int] = mapped_column(init=False, primary_key=True)
    username: Mapped[str]
    email: Mapped[str]
```

Until a base is registered, the `reflex db` commands manage the tables of every
`DeclarativeBase` subclass defined at module level or in a class body of a
module that the app or its pages import, alongside those of `rx.Model`,
including a base that an installed library defines. Only a base that its module
holds under its qualified name, such as `Base` or `Namespace.Base`, counts, so
one made by a factory and bound to a different name, or one made with the legacy
`declarative_base()`, is not detected: register it. To manage only some bases,
for example when another one belongs to a different database or to a library,
register each with `rx.ModelRegistry.register(Base)`: once a base is registered,
unregistered bases are left out. See [Tables](/docs/database/tables/) for column types and
[Relationships](/docs/database/relationships/) for foreign keys.

## Migrations

Reflex leverages [alembic](https://alembic.sqlalchemy.org/en/latest/)
to manage database schema changes.

Before the database feature can be used in a new app you must call `reflex db init`.
It runs `alembic init`, which writes `alembic.ini` and an `alembic/` directory
holding `env.py`, `script.py.mako` and `versions/`, then creates and applies a
migration script with the current schema. Reflex replaces the generated `env.py`
with one that loads the app, so every registered model is known to alembic, and
takes the database URL from `db_url` in `rxconfig.py`; the `sqlalchemy.url`
setting in `alembic.ini` is not used. These files belong to your app: edit
`env.py` to change how migrations are detected, for example to compare column types.

The `reflex db` commands are thin wrappers over alembic, so the `alembic`
command line works on the same environment:

| Reflex command | Alembic command |
| --- | --- |
| `reflex db makemigrations --message 'something changed'` | `alembic revision --autogenerate -m 'something changed'` |
| `reflex db migrate` | `alembic upgrade head` |
| `reflex db status` | `alembic history --indicate-current` |

Anything else alembic can do, such as `alembic downgrade -1`, works the same
way. `reflex db makemigrations` writes a revision only when `alembic check`
reports changes, and the generated `env.py` skips an empty autogenerated revision
for `alembic revision --autogenerate` too. Both evaluate the pages before
comparing the models, as `alembic check` does, so a model that only a page
function imports is compared too.

Generated scripts land in the `alembic/versions` directory. It is recommended
that they be inspected before applying them. Bear in mind that your newest
models will not be detected by the `reflex db makemigrations` command unless
imported and used somewhere within the application.

The `reflex db migrate` command is used to apply migration scripts to bring the
database up to date. During app startup, if Reflex detects that the current
database schema is not up to date, a warning will be displayed on the console.

```md alert info
# Upgrading an existing app

Apps initialized by an earlier Reflex release have a stock alembic `env.py` that does
not load the app. The next `reflex db` command, or `migrate()` call, replaces it
with the current template and keeps the previous file as `env.old` (or
`env.old.1`, and so on, if that name is taken); existing revisions are kept.

An `env.py` you edited yourself is kept as it is, as long as it no longer contains
the stock template's `target_metadata = None` line, which is how Reflex tells the
two apart. It then has none of the template's behavior, such as taking the
database URL from `rxconfig.py` or giving existing rows a new column's default,
and Reflex warns about it once. If it fails, for example on the placeholder URL
in `alembic.ini`, the startup check logs the error and the app still starts,
while the `reflex db` commands exit with it. To adopt the current template, move
your `env.py` aside and run `reflex db init`, which writes a missing `env.py` afresh.
```

For a local experiment, `create_all` creates any missing tables without
migrations. With the async engine it runs through `run_sync`, for example from a
one-off script:

```python
# create_tables.py
import asyncio

from my_app.db import engine
from my_app.models import Base


async def create_tables():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    # Close pooled connections before the script's event loop ends.
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(create_tables())
```

## Queries

Open a session from the factory inside an async event handler. The `async with`
block closes the session when it ends, and changes that were not committed are
rolled back. Await the calls that talk to the database.

```python
import reflex as rx
from sqlalchemy import select

from .db import Session
from .models import User


class UserState(rx.State):
    users: list[User] = []

    @rx.event
    async def add_user(self):
        async with Session() as session:
            session.add(User(username="test", email="admin@reflex.dev"))
            await session.commit()

    @rx.event
    async def load_users(self):
        async with Session() as session:
            self.users = (await session.scalars(select(User))).all()
```

Because `User` is a dataclass-mapped model, `self.users` serializes to the
frontend and each row renders with `rx.foreach(UserState.users, ...)`. See
[Queries](/docs/database/queries/) for updates, deletes, raw SQL, and long
queries in background tasks.

```md video https://youtube.com/embed/ITOZkzjtjUA?start=6835&end=8225
# Video: Tutorial of Database Model with Forms, Model Field Changes and Migrations, and adding a DateTime Field
```

## Migrating existing apps

`rx.Model` and `rx.session()` are deprecated as of Reflex 0.9.2 and will be
removed in 1.0. Existing apps move to the pattern above with these
replacements:

| Deprecated | Replacement |
| :--- | :--- |
| `class User(rx.Model, table=True)` | `class User(Base)` with `__tablename__` and `Mapped[...]` columns |
| implicit `id` primary key | `id: Mapped[int] = mapped_column(init=False, primary_key=True)` |
| `with rx.session() as session` in an event handler | `async with Session() as session` from your `async_sessionmaker`, in an `async` event handler |
| `async with rx.asession() as session` | `async with Session() as session` from your `async_sessionmaker` |
| `session.exec(select(User)).all()` | `(await session.scalars(select(User))).all()` |
| `session.exec(select(User)).first()` | `await session.scalar(select(User))` |
| `session.commit()` | `await session.commit()` |
| `sqlmodel.Field(foreign_key="user.id")` | `mapped_column(ForeignKey("user.id"))` |
| `sqlmodel.Relationship(back_populates=...)` | `relationship(back_populates=..., repr=False)` |

Columns, data, and migration history are unchanged, since both map to the same
tables. Existing apps that store naive datetimes should read
[Datetimes and SQLModel upgrades](/docs/database/tables/#datetimes-and-sqlmodel-upgrades)
before upgrading SQLModel.

## Beyond the ORM

For services such as Airtable, Databricks, or Snowflake, use their Python libraries or REST APIs in your backend. These connections are separate from the relational ORM described above. See the [AI and API integrations overview](/docs/ai/integrations/overview/) for available integrations and custom connection options.

To replace the in-memory data in the [dashboard tutorial](/docs/getting-started/dashboard-tutorial/), query your database into state and persist new records in the form's event handler. Refresh the state after a write so the table and chart display the latest results.

<!-- faqs-start -->
<!-- faqs-visible -->

## FAQ

### Which databases does Reflex support?

Reflex apps use SQLAlchemy to connect to MySQL, PostgreSQL, SQL Server, and SQLite. Define tables as Python classes, configure the database URL, and install the appropriate DBAPI driver. Queries run in the Python backend through database sessions.

### Can a Reflex app connect to MySQL, SQL Server, or SQLite instead of PostgreSQL?

Yes. Configure the database URL and driver for your chosen database. Many model and query patterns are portable, but review database-specific types, SQL features, constraints, and migrations when switching engines. Existing data must also be migrated.

### Can Reflex connect to data sources without a prebuilt connector, like Airtable or Databricks?

Yes. A Reflex app can use Python libraries or REST APIs to access Airtable, Databricks, Snowflake, and other services. Keep credentials in the backend, query the service in your application logic, and assign results to state for display.

<!-- faqs-end -->
