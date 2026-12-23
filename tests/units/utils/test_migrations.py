"""Tests for the alembic wrappers behind `reflex db` and the env.py they generate."""

from __future__ import annotations

import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING
from unittest import mock

import click.testing
import pytest
from reflex_base import constants
from reflex_base.config import get_config, reload_config
from reflex_base.environment import environment
from reflex_base.registry import RegistrationContext
from reflex_base.utils import log, serializers

import reflex.model
from reflex.model import Model, ModelRegistry, get_engine
from reflex.reflex import db_cli
from reflex.utils import migrations, prerequisites

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

pytest.importorskip("alembic")
sa = pytest.importorskip("sqlalchemy")
sqlmodel = pytest.importorskip("sqlmodel")

# Each schema step re-imports the app, redefining its model classes.
pytestmark = pytest.mark.filterwarnings(
    "ignore:This declarative base already contains a class with the same class name"
)

APP_NAME = "dbapp"
SQLMODEL_APP = """import datetime

import reflex as rx
import sqlalchemy as sa
import sqlmodel


class Thing(rx.Model, table=True):
{columns}


app = rx.App()
"""
SQLALCHEMY_APP = """import datetime

import reflex as rx
import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


rx.ModelRegistry.register(Base)


class Thing(Base):
    __tablename__ = "thing"
    id: Mapped[int] = mapped_column(primary_key=True)
{columns}


app = rx.App()
"""
# The same schema steps for both ORMs: a required column, then an added column
# with a default alongside the first one made optional, then only the new column.
COLUMNS = {
    "sqlmodel": (
        "    t1: str",
        '    t1: str | None = "default"\n    t2: str = "bar"',
        '    t2: str = "bar"',
    ),
    "sqlalchemy": (
        "    t1: Mapped[str] = mapped_column()",
        (
            '    t1: Mapped[str | None] = mapped_column(default="default")\n'
            '    t2: Mapped[str] = mapped_column(default="bar")'
        ),
        '    t2: Mapped[str] = mapped_column(default="bar")',
    ),
}
REGISTER_BASE = "rx.ModelRegistry.register(Base)\n"
# A DeclarativeBase app without the register line: its base is detected.
COLUMNS["unregistered"] = COLUMNS["sqlalchemy"]
APP_SOURCES = {
    "sqlmodel": SQLMODEL_APP,
    "sqlalchemy": SQLALCHEMY_APP,
    "unregistered": SQLALCHEMY_APP.replace(REGISTER_BASE, ""),
}
# The unregistered app beside an rx.Model, ``Legacy``, with the given columns.
MIXED_APP = (
    APP_SOURCES["unregistered"]
    .format(columns=COLUMNS["sqlalchemy"][0])
    .replace(
        "app = rx.App()",
        "class Legacy(rx.Model, table=True):\n{columns}\n\n\napp = rx.App()",
    )
)
# A second base, whose ``other`` table a registered ``Base`` keeps out.
OTHER_BASE = """

class OtherBase(DeclarativeBase):
    pass


class Other(OtherBase):
    __tablename__ = "other"
    id: Mapped[int] = mapped_column(primary_key=True)
"""
DROP_WARNING = "review it before running"


def _write_source(project: Path, source: str) -> None:
    """Write the app module and forget the old one.

    Args:
        project: The project directory.
        source: The source of the app module.
    """
    (project / APP_NAME / f"{APP_NAME}.py").write_text(source)
    _forget_app()


def _write_app(project: Path, orm: str, columns: str) -> None:
    """Write the app module with the given model columns and forget the old one.

    Args:
        project: The project directory.
        orm: Which app template to use: ``"sqlmodel"``, ``"sqlalchemy"`` or
            ``"unregistered"``.
        columns: The column definitions of the ``Thing`` model.
    """
    _write_source(project, APP_SOURCES[orm].format(columns=columns))


# The models registered before the project fixture ran, which the app's own
# registrations are trimmed back to between imports.
_registered_models: set = set()


def _forget_app() -> None:
    """Drop the imported app so the next alembic run imports the module afresh."""
    for name in [n for n in sys.modules if n.split(".", 1)[0] == APP_NAME]:
        del sys.modules[name]
    context = RegistrationContext.get()
    object.__setattr__(context, "_app", None)
    # Pages the module decorated with `rx.page` register again on re-import.
    context.decorated_pages.clear()
    ModelRegistry._metadata = None
    ModelRegistry.models.intersection_update(_registered_models)
    Model.metadata.clear()


@pytest.fixture
def project(
    tmp_working_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
    model_registry: type[ModelRegistry],
) -> Generator[Path, None, None]:
    """A Reflex project with a sqlite database and a one-model app, as the cwd.

    Yields:
        The project directory.
    """
    # POSIX form, which sqlite accepts on Windows too, keeps rxconfig.py a valid literal.
    db_url = f"sqlite:///{tmp_working_dir.as_posix()}/reflex.db"
    (tmp_working_dir / "rxconfig.py").write_text(
        "import reflex as rx\n\nconfig = rx.Config(\n"
        f'    app_name="{APP_NAME}", db_url="{db_url}", plugins=[rx.plugins.SitemapPlugin()]\n'
        ")\n"
    )
    (tmp_working_dir / APP_NAME).mkdir()
    (tmp_working_dir / APP_NAME / "__init__.py").touch()
    sys.modules.pop("rxconfig", None)
    # The db commands set the skip-compile flag for their process.
    monkeypatch.delenv(environment.REFLEX_SKIP_COMPILE.name, raising=False)
    _registered_models.clear()
    _registered_models.update(ModelRegistry.models)
    # Only the app's model bases are detected, not those of other test modules.
    find_bases = ModelRegistry._find_bases
    monkeypatch.setattr(
        ModelRegistry,
        "_find_bases",
        staticmethod(
            lambda: {
                base
                for base in find_bases()
                if base.__module__.partition(".")[0] == APP_NAME
            }
        ),
    )
    _write_app(tmp_working_dir, "sqlmodel", COLUMNS["sqlmodel"][0])
    yield tmp_working_dir
    _forget_app()
    sys.modules.pop("rxconfig", None)
    engine = reflex.model._ENGINE.pop(db_url, None)
    if engine is not None:
        engine.dispose()


def _db(*args: str, exit_code: int = 0) -> click.testing.Result:
    """Run a `reflex db` subcommand and check how it exited.

    Args:
        *args: The subcommand and its options.
        exit_code: The expected exit status.

    Returns:
        The invocation result.
    """
    result = click.testing.CliRunner().invoke(db_cli, list(args))
    assert result.exit_code == exit_code, (result.output, result.exception)
    return result


def _versions(project: Path) -> list[Path]:
    """List the revision scripts in creation order.

    Args:
        project: The project directory.

    Returns:
        The revision script paths.
    """
    return sorted(
        (project / "alembic" / "versions").glob("*.py"), key=lambda p: p.stat().st_mtime
    )


def _rows() -> list[tuple]:
    """Read every row of the ``thing`` table.

    Returns:
        The rows, ordered by id.
    """
    with get_engine().connect() as connection:
        return [
            tuple(row)
            for row in connection.execute(sa.text("SELECT * FROM thing ORDER BY id"))
        ]


def _table_names() -> set[str]:
    """Get the names of the tables in the project's database.

    Returns:
        The table names, including alembic's version table once initialized.
    """
    return set(sa.inspect(get_engine()).get_table_names())


def _errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The error messages logged so far, whatever level the logger is left at.

    Args:
        caplog: The log capture fixture.

    Returns:
        The messages of the captured records at ERROR or above.
    """
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.ERROR
    ]


def _warnings(caplog: pytest.LogCaptureFixture, text: str) -> list[str]:
    """The warning messages logged so far that contain the given text.

    Args:
        caplog: The log capture fixture.
        text: The text to look for.

    Returns:
        The messages of the matching records at WARNING.
    """
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING and text in record.getMessage()
    ]


def _alembic(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the bare alembic command line in the project directory.

    Args:
        project: The project directory, holding alembic.ini.
        *args: The alembic command and its options.

    Returns:
        The completed process, with its output captured.
    """
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        capture_output=True,
        text=True,
        cwd=project,
        check=False,
    )


def test_run_invokes_the_alembic_command_line(monkeypatch: pytest.MonkeyPatch):
    """`run` hands the arguments to alembic's own CLI against ALEMBIC_CONFIG."""
    monkeypatch.setenv("ALEMBIC_CONFIG", __file__)
    main = mock.Mock()
    monkeypatch.setattr("alembic.config.main", main)

    migrations.run("upgrade", "head")

    main.assert_called_once_with(
        argv=["--raiseerr", "--config", __file__, "upgrade", "head"], prog="alembic"
    )


def test_init_creates_environment_and_initial_revision(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """`reflex db init` writes the reflex template and applies the first revision."""
    result = _db("init")

    assert (project / "alembic.ini").exists()
    assert (project / "alembic" / "script.py.mako").exists()
    assert (project / "alembic" / "env.py").read_text() == (
        migrations.TEMPLATE_ENV_PY.read_text()
    )
    (initial,) = _versions(project)
    assert initial.name.endswith("_initial_revision.py")
    script = initial.read_text()
    assert "import sqlmodel" in script
    assert "sqlmodel.sql.sqltypes.AutoString()" in script
    assert _table_names() == {"alembic_version", "thing"}
    # Alembic reports only the revision script, not the template files it
    # wrote, and gives no advice to edit the connection settings.
    (generated,) = [
        line for line in result.output.splitlines() if line.startswith("Generating")
    ]
    assert "_initial_revision.py" in generated
    assert "Please edit" not in result.output

    _db("init")
    assert "Database is already initialized" in caplog.text
    assert len(_versions(project)) == 1


def test_init_writes_a_missing_env_py(project: Path, caplog: pytest.LogCaptureFixture):
    """`reflex db init` writes env.py from the template when it is missing.

    This is how an env.py edited by hand is replaced: move it aside, run init.
    """
    caplog.set_level(logging.INFO)
    _db("init")
    env_py = project / "alembic" / "env.py"
    env_py.unlink()

    _db("init")

    assert env_py.read_text() == migrations.TEMPLATE_ENV_PY.read_text()
    assert "from the template" in caplog.text
    assert len(_versions(project)) == 1


def test_init_without_db_url(
    project: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """`reflex db init` refuses to run without a configured database."""
    monkeypatch.setattr(
        "reflex.reflex.get_config", mock.Mock(return_value=mock.Mock(db_url=None))
    )

    _db("init")

    assert "db_url is not configured" in caplog.text
    assert not (project / "alembic.ini").exists()


@pytest.mark.parametrize("orm", ["sqlmodel", "sqlalchemy", "unregistered"])
def test_makemigrations_and_migrate_follow_model_changes(project: Path, orm: str):
    """Autogenerated revisions add, default and drop columns; no-ops write nothing.

    Args:
        project: The project directory.
        orm: Which ORM the app's models use.
    """
    v1, v2, v3 = COLUMNS[orm]
    _write_app(project, orm, v1)
    _db("init")
    with get_engine().begin() as connection:
        connection.execute(sa.text("INSERT INTO thing (t1) VALUES ('foo')"))

    # Nothing changed: no revision is written, unlike plain `alembic revision`.
    _db("makemigrations", "--message", "nothing")
    assert len(_versions(project)) == 1

    # Add t2 with a default: existing rows receive it as a server default.
    _write_app(project, orm, v2)
    _db("makemigrations", "--message", "add t2")
    assert len(_versions(project)) == 2
    assert "server_default=sa.text(\"'bar'\")" in _versions(project)[-1].read_text()
    _db("migrate")
    with get_engine().begin() as connection:
        connection.execute(
            sa.text("INSERT INTO thing (t1, t2) VALUES ('default', 'baz')")
        )
    assert _rows() == [(1, "foo", "bar"), (2, "default", "baz")]

    # Drop t1.
    _write_app(project, orm, v3)
    _db("makemigrations")
    _db("migrate")
    assert len(_versions(project)) == 3
    assert _rows() == [(1, "bar"), (2, "baz")]

    # Changing a column type is not detected (compare_type is off).
    _write_app(project, orm, v3.replace("str", "int"))
    _db("makemigrations")
    assert len(_versions(project)) == 3


def test_forgotten_register_keeps_the_tables(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """Dropping the register line of a DeclarativeBase changes nothing.

    Its tables are still compared, so no path writes a revision dropping them.
    """
    _write_app(project, "sqlalchemy", COLUMNS["sqlalchemy"][0])
    _db("init")
    with get_engine().begin() as connection:
        connection.execute(sa.text("INSERT INTO thing (t1) VALUES ('foo')"))
    _write_app(project, "unregistered", COLUMNS["sqlalchemy"][0])

    _db("makemigrations", "--message", "unregistered")
    assert len(_versions(project)) == 1
    _db("migrate")
    prerequisites.check_schema_up_to_date()
    assert reflex.model.migrate(autogenerate=True) is True
    with get_engine().connect() as connection:
        assert not reflex.model.alembic_autogenerate(connection)

    assert len(_versions(project)) == 1
    assert _rows() == [(1, "foo")]
    assert _errors(caplog) == []
    check = _alembic(project, "check")
    assert check.returncode == 0, check.stderr
    revision = _alembic(project, "revision", "--autogenerate", "-m", "unregistered")
    assert revision.returncode == 0, revision.stderr
    assert len(_versions(project)) == 1


def test_unregistered_base_beside_rx_model(project: Path):
    """An unregistered DeclarativeBase and rx.Model share one migration history."""
    _write_source(project, MIXED_APP.format(columns="    note: str"))
    _db("init")
    assert _table_names() == {"alembic_version", "legacy", "thing"}
    with get_engine().begin() as connection:
        connection.execute(sa.text("INSERT INTO thing (t1) VALUES ('foo')"))

    _write_source(
        project, MIXED_APP.format(columns='    note: str\n    extra: str = "x"')
    )
    _db("makemigrations", "--message", "add extra")
    _db("migrate")

    assert len(_versions(project)) == 2
    assert "drop" not in _versions(project)[-1].read_text().split("def downgrade")[0]
    assert _rows() == [(1, "foo")]
    assert "extra" in {
        column["name"] for column in sa.inspect(get_engine()).get_columns("legacy")
    }


def test_registered_base_excludes_unregistered_bases(project: Path):
    """Registering a base limits migrations to registered ones, e.g. for one database.

    Without the register line, every base is detected again.
    """
    registered = APP_SOURCES["sqlalchemy"].format(columns=COLUMNS["sqlalchemy"][0])
    _write_source(
        project, registered.replace("app = rx.App()", f"{OTHER_BASE}\n\napp = rx.App()")
    )
    _db("init")
    assert _table_names() == {"alembic_version", "thing"}

    _write_source(
        project,
        registered.replace(REGISTER_BASE, "").replace(
            "app = rx.App()", f"{OTHER_BASE}\n\napp = rx.App()"
        ),
    )
    _db("makemigrations", "--message", "add other")
    _db("migrate")

    assert _table_names() == {"alembic_version", "other", "thing"}
    assert (
        "drop_table" not in _versions(project)[-1].read_text().split("def downgrade")[0]
    )


def test_autogenerate_warns_when_it_drops_tables(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """A revision that drops a table, such as a deleted model's, says so once."""
    _db("init")
    _write_source(project, "import reflex as rx\n\n\napp = rx.App()\n")
    caplog.clear()

    _db("makemigrations", "--message", "delete thing")

    assert "op.drop_table('thing')" in _versions(project)[-1].read_text()
    (warning,) = _warnings(caplog, DROP_WARNING)
    assert "'thing'" in warning
    caplog.clear()
    prerequisites.check_schema_up_to_date()
    assert _warnings(caplog, DROP_WARNING) == []


def test_callable_default_is_evaluated_for_existing_rows(project: Path):
    """A callable default becomes a literal server default, so existing rows migrate."""
    _db("init")
    with get_engine().begin() as connection:
        connection.execute(sa.text("INSERT INTO thing (t1) VALUES ('existing')"))

    _write_app(
        project,
        "sqlmodel",
        "    t1: str\n"
        "    created: datetime.datetime = sqlmodel.Field(\n"
        "        default_factory=datetime.datetime.now, sa_type=sa.DateTime(timezone=False)\n"
        "    )\n"
        '    note: str | None = sqlmodel.Field(default_factory=lambda: "generated")\n'
        "    count: int = 5",
    )
    _db("makemigrations", "--message", "defaults")
    _db("migrate")

    ((_, t1, created, note, count),) = _rows()
    assert (t1, note, count) == ("existing", "generated", 5)
    assert created


ENUM_APP = SQLMODEL_APP.replace(
    "import datetime\n", "import datetime\nimport enum\n"
).replace(
    "class Thing(",
    'class Level(str, enum.Enum):\n    LOW = "low"\n    HIGH = "high"\n\n\nclass Thing(',
)


def test_defaults_without_an_untyped_sql_literal(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """An Enum default is written through its column type; a JSON default has no SQL form.

    A nullable JSON column is added without a server default and a NOT NULL one
    is refused, since the existing rows would get no value. A value the column
    type rejects, like a naive datetime in a UTC column, keeps its untyped literal.
    """
    _db("init")
    with get_engine().begin() as connection:
        connection.execute(sa.text("INSERT INTO thing (t1) VALUES ('existing')"))
    columns = (
        "    t1: str\n"
        "    level: Level = Level.HIGH\n"
        "    tags: list | None = sqlmodel.Field(default=[], sa_type=sa.JSON)\n"
        "    created: datetime.datetime = sqlmodel.Field(\n"
        "        default_factory=datetime.datetime.now\n"
        "    )"
    )
    _write_source(project, ENUM_APP.format(columns=columns))
    caplog.clear()
    _db("makemigrations", "--message", "defaults")
    assert _warnings(caplog, "") == [
        (
            "The column 'thing.tags' is added without a server default, since its "
            "default [] has no SQL literal form: existing rows will hold NULL. "
            "Review the revision before running reflex db migrate."
        )
    ]
    assert [
        line.strip()
        for line in _versions(project)[-1].read_text().splitlines()
        if "'tags'" in line
    ] == [
        "batch_op.add_column(sa.Column('tags', sa.JSON(), nullable=True))",
        "batch_op.drop_column('tags')",
    ]
    _db("migrate")
    ((_, t1, level, tags, created),) = _rows()
    assert (t1, level, tags) == ("existing", "HIGH", None)
    assert created
    caplog.clear()

    _write_source(
        project,
        ENUM_APP.format(
            columns=f"{columns}\n"
            "    labels: list = sqlmodel.Field(default=[], sa_type=sa.JSON)"
        ),
    )
    _db("makemigrations", "--message", "json", exit_code=1)
    assert _errors(caplog) == [
        (
            "Cannot add the NOT NULL column 'thing.labels' with the default [], which "
            "has no SQL literal form: the migration has no value for rows that a "
            "database already holds. Set server_default=... or make the column "
            "nullable."
        )
    ]
    assert len(_versions(project)) == 2


def test_default_raising_for_the_migration(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """A default that raises when the migration evaluates it gives no value for existing rows.

    Like one reading the inserted row from the INSERT's context, which it does
    not get there. A NOT NULL column with such a default is refused, and a
    nullable one is added without a server default, as for a default with no
    SQL literal form.
    """
    t1 = "    t1: Mapped[str] = mapped_column()"
    _write_app(project, "sqlalchemy", t1)
    _db("init")
    with get_engine().begin() as connection:
        connection.execute(sa.text("INSERT INTO thing (t1) VALUES ('existing')"))
    code = (
        "    code: Mapped[{}] = mapped_column(\n"
        "        default=lambda context: context.get_current_parameters()['t1'].upper()\n"
        "    )"
    )
    failure = (
        "AttributeError: 'NoneType' object has no attribute 'get_current_parameters'"
    )
    caplog.clear()

    _write_app(project, "sqlalchemy", f"{t1}\n{code.format('str')}")
    _db("makemigrations", "--message", "required", exit_code=1)
    assert _errors(caplog) == [
        (
            "Cannot add the NOT NULL column 'thing.code' with a default that raised "
            f"when evaluated for the migration ({failure}): the migration has no "
            "value for rows that a database already holds. Set server_default=... or "
            "make the column nullable."
        )
    ]
    assert len(_versions(project)) == 1
    caplog.clear()

    _write_app(
        project,
        "sqlalchemy",
        f"{t1}\n    score: Mapped[int] = mapped_column(default=lambda: dict()['no'])",
    )
    _db("makemigrations", "--message", "raising", exit_code=1)
    assert _errors(caplog) == [
        (
            "Cannot add the NOT NULL column 'thing.score' with a default that raised "
            "when evaluated for the migration (KeyError: 'no'): the migration has no "
            "value for rows that a database already holds. Set server_default=... or "
            "make the column nullable."
        )
    ]
    assert len(_versions(project)) == 1
    caplog.clear()

    _write_app(project, "sqlalchemy", f"{t1}\n{code.format('str | None')}")
    _db("makemigrations", "--message", "optional")
    assert _warnings(caplog, "") == [
        (
            "The column 'thing.code' is added without a server default, since its "
            f"default raised when evaluated for the migration ({failure}): existing "
            "rows will hold NULL. Review the revision before running reflex db "
            "migrate."
        )
    ]
    assert [
        line.strip()
        for line in _versions(project)[-1].read_text().splitlines()
        if "'code'" in line
    ] == [
        "batch_op.add_column(sa.Column('code', sa.String(), nullable=True))",
        "batch_op.drop_column('code')",
    ]
    _db("migrate")
    assert _rows() == [(1, "existing", None)]


DATACLASS_APP = SQLALCHEMY_APP.replace(
    "from sqlalchemy.orm import DeclarativeBase,",
    "from sqlalchemy.orm import DeclarativeBase, MappedAsDataclass,",
).replace(
    "class Base(DeclarativeBase):", "class Base(MappedAsDataclass, DeclarativeBase):"
)

LEGACY_MODEL = "class Legacy(rx.Model, table=True):\n    note: str = ''\n\n\n"
SUBCLASS_MODEL = (
    "class Special(Thing):\n"
    "    extra: Mapped[int] = mapped_column(default_factory=lambda: 1)\n\n\n"
)


def test_default_factory_column_is_refused(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """A NOT NULL column filled by a dataclass ``default_factory`` is not autogenerated.

    The factory is invisible to the table, so the revision would add the column
    with no value for the existing rows. A literal default still becomes the
    server default; a nullable column needs none.
    """
    id_column = "id: Mapped[int] = mapped_column(primary_key=True)"
    # An rx.Model table beside Base makes the hook see copies of the columns.
    source = DATACLASS_APP.replace(
        id_column, "id: Mapped[int] = mapped_column(primary_key=True, init=False)"
    ).replace("app = rx.App()", f"{LEGACY_MODEL}app = rx.App()")
    t1 = "    t1: Mapped[str] = mapped_column()"
    _write_source(project, source.format(columns=t1))
    _db("init")
    with get_engine().begin() as connection:
        connection.execute(sa.text("INSERT INTO thing (t1) VALUES ('foo')"))
    caplog.clear()

    _write_source(
        project,
        source.format(
            columns=f"{t1}\n    score: Mapped[int] = mapped_column(default_factory=lambda: 7)"
        ),
    )
    _db("makemigrations", "--message", "factory", exit_code=1)
    (message,) = _errors(caplog)
    assert "'thing.score'" in message
    assert "server_default" in message
    assert len(_versions(project)) == 1
    check = _alembic(project, "check")
    assert check.returncode != 0
    assert "'thing.score'" in check.stderr
    caplog.clear()

    # A column whose key differs from its name is found by its key.
    _write_source(
        project,
        source.format(
            columns=(
                f"{t1}\n    score: Mapped[int] = mapped_column(\n"
                "        'points', key='points_key', default_factory=lambda: 7\n    )"
            )
        ),
    )
    _db("makemigrations", "--message", "keyed factory", exit_code=1)
    (message,) = _errors(caplog)
    assert "'thing.points'" in message
    assert len(_versions(project)) == 1
    caplog.clear()

    # A subclass column on the parent's table is found by the subclass mapper.
    _write_source(
        project,
        source.format(columns=t1).replace(
            "app = rx.App()", f"{SUBCLASS_MODEL}app = rx.App()"
        ),
    )
    _db("makemigrations", "--message", "subclass factory", exit_code=1)
    (message,) = _errors(caplog)
    assert "'thing.extra'" in message
    assert len(_versions(project)) == 1

    _write_source(
        project,
        source.format(
            columns=(
                f"{t1}\n"
                "    score: Mapped[int] = mapped_column(default=7)\n"
                "    note: Mapped[str | None] = mapped_column(default_factory=lambda: 'n')"
            )
        ),
    )
    _db("makemigrations", "--message", "literal")
    assert "server_default=sa.text('7')" in _versions(project)[-1].read_text()
    _db("migrate")
    assert _rows() == [(1, "foo", 7, None)]


@pytest.mark.skipif(
    not hasattr(sqlmodel, "UTCDateTime"), reason="SQLModel before 0.0.45"
)
def test_utc_datetime_migration_and_roundtrip(project: Path):
    """Generated UTC migrations work on fresh databases and retain aware datetimes."""
    import datetime

    _write_app(project, "sqlmodel", "    created_at: datetime.datetime")
    _db("init")
    (initial,) = _versions(project)
    assert "sqlmodel.sql.sqltypes.UTCDateTime()" in initial.read_text()

    value = datetime.datetime(
        2026, 9, 21, 12, tzinfo=datetime.timezone(datetime.timedelta(hours=5))
    )
    thing = sys.modules[f"{APP_NAME}.{APP_NAME}"].Thing
    with reflex.model.session() as session:
        session.add(thing(created_at=value))
        session.commit()
        stored = session.exec(sqlmodel.select(thing)).one()
        assert stored.created_at == value
        assert stored.created_at.utcoffset() == datetime.timedelta(0)

    get_engine().dispose()
    (project / "reflex.db").unlink()
    _db("migrate")
    with reflex.model.session() as session:
        assert session.exec(sqlmodel.select(thing)).all() == []


def test_schema_checks_point_at_the_next_command(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """Pending model changes and unapplied scripts are reported with the fix."""
    _db("init")
    prerequisites.check_schema_up_to_date()
    assert _errors(caplog) == []

    _write_app(project, "sqlmodel", COLUMNS["sqlmodel"][1])
    prerequisites.check_schema_up_to_date()
    assert "Detected database schema changes" in caplog.text
    assert "reflex db makemigrations" in caplog.text
    caplog.clear()

    _db("makemigrations")
    prerequisites.check_schema_up_to_date()
    assert "Target database is not up to date." in caplog.text
    assert "reflex db migrate" in caplog.text
    caplog.clear()

    # Another autogenerate fails the same way, as a CLI error.
    _db("makemigrations", exit_code=1)
    assert "Target database is not up to date." in caplog.text
    assert "reflex db migrate" in caplog.text
    caplog.clear()

    _db("migrate")
    assert _errors(caplog) == []


def test_status_shows_history_with_current_revision(
    project: Path, monkeypatch: pytest.MonkeyPatch
):
    """`reflex db status` is alembic's history with the applied revision marked."""
    _db("init")
    _write_app(project, "sqlmodel", COLUMNS["sqlmodel"][1])
    _db("makemigrations", "--message", "add t2")
    # Alembic prints to the stdout it was imported with, which no capture
    # fixture replaces, so collect what it prints instead.
    printed = mock.Mock()
    monkeypatch.setattr("alembic.config.Config.print_stdout", printed)

    _db("status")

    output = "\n".join(str(call.args[-1]) for call in printed.call_args_list)
    assert "(current), Initial revision" in output
    assert "(head), add t2" in output


def test_commands_require_an_initialized_database(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """Without alembic.ini the commands exit with status 1 and the init hint."""
    for args in (["migrate"], ["makemigrations"], ["status"]):
        _db(*args, exit_code=1)
        assert "reflex db init" in caplog.text
    assert not (project / "alembic").exists()


def test_commands_without_db_url(
    project: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Without db_url the commands say so and exit with status 1."""
    # Written to the file: importing the app reloads the config from it.
    (project / "rxconfig.py").write_text(
        "import reflex as rx\n\nconfig = rx.Config(\n"
        f'    app_name="{APP_NAME}", plugins=[rx.plugins.SitemapPlugin()]\n'
        ")\n"
    )
    sys.modules.pop("rxconfig", None)
    reload_config()
    main = mock.Mock()
    monkeypatch.setattr("alembic.config.main", main)

    for args in (["migrate"], ["makemigrations"], ["status"]):
        _db(*args, exit_code=1)
        assert "db_url is not configured" in caplog.text
    main.assert_not_called()


def test_legacy_env_is_updated_with_a_backup(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """A stock alembic env.py from an older release is replaced, keeping it as env.old."""
    import alembic.config

    caplog.set_level(logging.INFO)
    _db("init")
    env_py = project / "alembic" / "env.py"
    env_old = project / "alembic" / "env.old"
    stock_env = Path(alembic.config.Config().get_template_directory(), "generic")
    stock_env_py = (stock_env / "env.py").read_text()
    ini = (project / "alembic.ini").read_text()

    # The startup check only points at the fix.
    env_py.write_text(stock_env_py)
    assert migrations.is_legacy_env()
    prerequisites.check_schema_up_to_date()
    assert "earlier Reflex release" in caplog.text
    assert env_py.read_text() == stock_env_py
    caplog.clear()

    # The commands and the model helpers update env.py themselves. The helpers
    # warn, since the process that calls them may show nothing less.
    runs: list[tuple[Callable[[], object], int]] = [
        (lambda: _db("migrate"), logging.INFO),
        (lambda: _db("status"), logging.INFO),
        (lambda: _db("init"), logging.INFO),
        (reflex.model.migrate, logging.WARNING),
        (lambda: reflex.model.alembic_autogenerate(mock.Mock()), logging.WARNING),
    ]
    for run, level in runs:
        env_py.write_text(stock_env_py)
        env_old.unlink(missing_ok=True)
        run()
        assert not migrations.is_legacy_env()
        assert env_py.read_text() == migrations.TEMPLATE_ENV_PY.read_text()
        assert env_old.read_text() == stock_env_py
        assert [
            record.levelno
            for record in caplog.records
            if "env.old" in record.getMessage()
        ] == [level]
        caplog.clear()
    assert (project / "alembic.ini").read_text() == ini
    assert len(_versions(project)) == 1

    _write_app(project, "sqlmodel", COLUMNS["sqlmodel"][1])
    _db("makemigrations")
    _db("migrate")
    assert len(_versions(project)) == 2


def test_migrate_autogenerate_at_import_before_the_app(project: Path):
    """`migrate(autogenerate=True)` at module level works before `app = rx.App()` exists."""
    _db("init")
    (project / APP_NAME / f"{APP_NAME}.py").write_text(
        "import reflex as rx\n\n\n"
        f"class Thing(rx.Model, table=True):\n{COLUMNS['sqlmodel'][1]}\n\n\n"
        "rx.Model.migrate(autogenerate=True)\n\n\napp = rx.App()\n"
    )
    _forget_app()

    # What `reflex run` does first: import the app.
    prerequisites.get_app()

    assert len(_versions(project)) == 2
    assert "t2" in _versions(project)[-1].read_text()


def test_is_legacy_env_without_script_directory(project: Path):
    """A missing script directory is left for the alembic command to report."""
    _db("init")
    (project / "alembic.ini").write_text("[alembic]\nscript_location = missing\n")

    assert not migrations.is_legacy_env()


def test_migrate_helpers_run_alembic(project: Path, caplog: pytest.LogCaptureFixture):
    """`reflex.model.migrate` and the deprecated `rx.Model` hooks drive alembic."""
    assert reflex.model.migrate() is None
    assert Model.migrate() is None
    assert "reflex.Model has been deprecated" in caplog.text

    reflex.model.alembic_init()
    assert reflex.model.migrate(autogenerate=True) is True
    assert len(_versions(project)) == 1
    assert _table_names() == {"alembic_version", "thing"}

    _write_app(project, "sqlmodel", COLUMNS["sqlmodel"][1])
    assert Model.migrate(autogenerate=True) is True
    assert len(_versions(project)) == 2
    assert _rows() == []
    # Unlike the commands, the helper never touches the compile flag.
    assert environment.REFLEX_SKIP_COMPILE.getenv() is None
    prerequisites.check_schema_up_to_date()
    assert "schema changes" not in caplog.text

    # A database behind the scripts is brought to head before autogenerating.
    get_engine().dispose()
    (project / "reflex.db").unlink()
    assert reflex.model.migrate(autogenerate=True) is True
    assert len(_versions(project)) == 2
    assert _table_names() == {"alembic_version", "thing"}


def test_migrate_helper_keeps_the_process_logging(project: Path):
    """`migrate()` leaves logging as the calling process set it up.

    Only the `alembic` command line applies the logging settings in alembic.ini.
    """
    _db("init")
    _write_app(project, "sqlmodel", COLUMNS["sqlmodel"][1])
    _db("makemigrations", "--message", "add t2")

    code = (
        "import logging\n"
        "import reflex.model\n"
        "assert reflex.model.migrate() is True\n"
        "print(logging.getLogger().handlers, logging.getLogger('alembic').level)"
    )
    run = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        cwd=project,
        check=False,
    )

    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines()[-1] == "[] 0"
    assert "Running upgrade" not in run.stdout + run.stderr


def test_autogenerate_evaluates_pages(project: Path, caplog: pytest.LogCaptureFixture):
    """Autogenerate evaluates the pages, so a model a page imports lazily is compared.

    Every page is evaluated, not only those the stateful-pages marker of an
    earlier `reflex run` names: with the marker in place, a skip-compile load
    evaluates no page at all, and the lazily imported model would be dropped.
    The schema check after `reflex db migrate` and at startup sees it too.
    """
    (project / APP_NAME / "lazy.py").write_text(
        "import reflex as rx\n\n\nclass Lazy(rx.Model, table=True):\n    name: str\n"
    )
    (project / APP_NAME / f"{APP_NAME}.py").write_text(
        "import reflex as rx\n\n\n"
        "class Thing(rx.Model, table=True):\n    t1: str\n\n\n"
        "@rx.page(route='/lazy')\ndef lazy_page():\n"
        f"    from {APP_NAME}.lazy import Lazy  # noqa: F401\n\n    return rx.text('lazy')\n\n\n"
        "app = rx.App()\n"
    )
    _forget_app()
    # What `reflex run` leaves behind for an app whose pages create no state.
    marker = prerequisites.get_backend_dir() / constants.Dirs.STATEFUL_PAGES
    marker.parent.mkdir(parents=True)
    marker.write_text("[]")

    _db("init")

    assert _table_names() == {"alembic_version", "lazy", "thing"}

    _forget_app()
    _db("makemigrations", "--message", "nothing changed")

    assert len(_versions(project)) == 1

    _forget_app()
    _db("migrate")
    assert _errors(caplog) == []

    _forget_app()
    prerequisites.get_compiled_app(dry_run=True, check_if_schema_up_to_date=True)
    assert _errors(caplog) == []


def test_db_commands_do_not_serialize_the_initial_state(project: Path):
    """The db commands evaluate the pages without serializing the initial state.

    Without a frontend compile, the libraries compiler plugins bundle are not
    registered, so a serializer that requires one, like reflex-enterprise's, would
    fail a fresh `reflex db init`, `makemigrations` or `migrate`. The serializer
    here raises whenever it is called, so the test does not depend on which
    libraries an earlier test bundled.
    """
    (project / APP_NAME / f"{APP_NAME}.py").write_text(
        "import reflex as rx\n\n\n"
        "class Thing(rx.Model, table=True):\n    t1: str\n\n\n"
        "class Strict:\n    pass\n\n\n"
        "@rx.serializer\n"
        "def serialize_strict(value: Strict) -> str:\n"
        "    raise ValueError('The initial state was serialized')\n\n\n"
        "class StrictState(rx.State):\n    value: Strict = Strict()\n\n\n"
        "def index():\n    return rx.text(StrictState.router.page.path)\n\n\n"
        "app = rx.App()\napp.add_page(index)\n"
    )
    _forget_app()
    original_serializers = serializers.SERIALIZERS.copy()
    original_serializer_types = serializers.SERIALIZER_TYPES.copy()
    try:
        # The app module stays imported: a second import would redefine its state.
        _db("init")
        _db("makemigrations", "--message", "nothing changed")
        _db("migrate")
    finally:
        serializers.SERIALIZERS.clear()
        serializers.SERIALIZERS.update(original_serializers)
        serializers.SERIALIZER_TYPES.clear()
        serializers.SERIALIZER_TYPES.update(original_serializer_types)
        serializers.get_serializer.cache_clear()
        serializers.get_serializer_type.cache_clear()

    assert _table_names() == {"alembic_version", "thing"}


def test_schema_check_sees_models_registered_after_an_upgrade(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """A second alembic run in one process compares the models registered since.

    With more than one model base registered, the metadata handed to alembic is
    built once per run; `reflex db migrate` runs alembic before it evaluates the
    pages, so the schema check afterwards must not reuse the upgrade's view.
    """
    (project / APP_NAME / "lazy.py").write_text(
        "import reflex as rx\n\n\nclass Lazy(rx.Model, table=True):\n    name: str\n"
    )
    (project / APP_NAME / f"{APP_NAME}.py").write_text(
        APP_SOURCES["sqlalchemy"]
        .format(columns=COLUMNS["sqlalchemy"][0])
        .replace(
            "app = rx.App()",
            "@rx.page(route='/lazy')\ndef lazy_page():\n"
            f"    from {APP_NAME}.lazy import Lazy  # noqa: F401\n\n"
            "    return rx.text('lazy')\n\n\napp = rx.App()",
        )
    )
    _forget_app()
    _db("init")
    assert _table_names() == {"alembic_version", "lazy", "thing"}
    _forget_app()

    _db("migrate")

    assert _errors(caplog) == []


def test_unregistered_base_imported_by_a_page_is_detected(project: Path):
    """A DeclarativeBase that only a page imports is detected once the pages run."""
    (project / APP_NAME / "lazy.py").write_text(
        "from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column\n\n\n"
        "class LazyBase(DeclarativeBase):\n    pass\n\n\n"
        "class Lazy(LazyBase):\n    __tablename__ = 'lazy'\n"
        "    id: Mapped[int] = mapped_column(primary_key=True)\n"
    )
    _write_source(
        project,
        SQLMODEL_APP.format(columns="    t1: str").replace(
            "app = rx.App()",
            "@rx.page(route='/lazy')\ndef lazy_page():\n"
            f"    from {APP_NAME}.lazy import Lazy  # noqa: F401\n\n"
            "    return rx.text('lazy')\n\n\napp = rx.App()",
        ),
    )

    _db("init")

    assert _table_names() == {"alembic_version", "lazy", "thing"}
    _forget_app()
    _db("makemigrations", "--message", "nothing changed")
    assert len(_versions(project)) == 1
    check = _alembic(project, "check")
    assert check.returncode == 0, check.stderr


def test_import_time_migrate_does_not_nest_alembic_runs(project: Path):
    """An app calling `rx.Model.migrate()` at import works under every command."""
    body = (
        "import reflex as rx\n\n\n"
        "class Thing(rx.Model, table=True):\n{columns}\n\n\n"
        "rx.Model.migrate()\n\n\napp = rx.App()\n"
    )
    (project / APP_NAME / f"{APP_NAME}.py").write_text(
        body.format(columns="    t1: str")
    )
    _forget_app()

    _db("init")
    _db("migrate")
    assert _table_names() == {"alembic_version", "thing"}

    (project / APP_NAME / f"{APP_NAME}.py").write_text(
        body.format(columns=COLUMNS["sqlmodel"][1])
    )
    _forget_app()
    _db("makemigrations", "--message", "add t2")
    assert len(_versions(project)) == 2
    upgrade = _alembic(project, "upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr
    assert "Running upgrade" in upgrade.stderr
    assert not migrations._loading_app


def test_alembic_command_line_runs_standalone(project: Path):
    """The generated environment works for `alembic` itself, without `reflex db`."""
    _db("init")
    _write_app(project, "sqlmodel", COLUMNS["sqlmodel"][1])

    check = _alembic(project, "check")
    assert check.returncode != 0
    assert "New upgrade operations detected" in check.stderr

    revision = _alembic(project, "revision", "--autogenerate", "-m", "standalone")
    assert revision.returncode == 0, revision.stderr
    assert len(_versions(project)) == 2

    upgrade = _alembic(project, "upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr
    assert "Running upgrade" in upgrade.stderr

    check = _alembic(project, "check")
    assert check.returncode == 0, check.stderr
    assert "No new upgrade operations detected." in check.stdout


def test_alembic_command_line_evaluates_pages_when_comparing_models(project: Path):
    """Bare `alembic check` and `revision --autogenerate` see models pages import lazily.

    `alembic upgrade` leaves the pages alone: a page may query the database it
    is about to migrate.
    """
    marker = project / "evaluated"
    (project / APP_NAME / "lazy.py").write_text(
        "import reflex as rx\n\n\nclass Lazy(rx.Model, table=True):\n    name: str\n"
    )
    (project / APP_NAME / f"{APP_NAME}.py").write_text(
        "from pathlib import Path\n\nimport reflex as rx\n\n\n"
        "class Thing(rx.Model, table=True):\n    t1: str\n\n\n"
        "@rx.page(route='/lazy')\ndef lazy_page():\n"
        f"    from {APP_NAME}.lazy import Lazy  # noqa: F401\n\n"
        f"    Path('{marker.as_posix()}').touch()\n    return rx.text('lazy')\n\n\n"
        "app = rx.App()\n"
    )
    _forget_app()
    _db("init")
    assert _table_names() == {"alembic_version", "lazy", "thing"}
    marker.unlink()

    check = _alembic(project, "check")
    assert check.returncode == 0, check.stderr
    assert marker.exists()

    marker.unlink()
    revision = _alembic(project, "revision", "--autogenerate", "-m", "nothing changed")
    assert revision.returncode == 0, revision.stderr
    assert len(_versions(project)) == 1
    assert marker.exists()

    marker.unlink()
    upgrade = _alembic(project, "upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr
    assert not marker.exists()


def test_deprecated_migration_helpers_run_through_env_py(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """The deprecated `reflex.model` helpers still work, through the generated env.py."""
    caplog.set_level(logging.WARNING)
    _db("init")
    _write_app(project, "sqlmodel", COLUMNS["sqlmodel"][1])

    with get_engine().connect() as connection:
        assert reflex.model.alembic_autogenerate(connection, message="add t2")
    assert len(_versions(project)) == 2
    assert reflex.model.migrate() is True
    with get_engine().connect() as connection:
        assert not reflex.model.alembic_autogenerate(
            connection, write_migration_scripts=False
        )

    current, revisions = reflex.model.get_migration_history()
    assert [revision.doc for revision in revisions] == ["Initial revision", "add t2"]
    assert current == revisions[-1].revision
    assert Model.get_migration_history()[0] == current
    reached = [False]
    lines = [
        reflex.model.format_revision(revision, current, reached)
        for revision in revisions
    ]
    assert all("[green]✓[/green]" in line for line in lines)
    assert lines[-1].endswith(f"{current} (head), add t2")
    for name in ("alembic_autogenerate", "get_migration_history", "format_revision"):
        assert f"reflex.model.{name}" in caplog.text


# What a 0.10.x user made of the stock env.py: models wired in, URL left as is.
HAND_EDITED_METADATA = (
    "from sqlmodel import SQLModel\ntarget_metadata = SQLModel.metadata"
)
REGISTRY_METADATA = (
    "from reflex.model import ModelRegistry\n"
    "target_metadata = ModelRegistry.get_metadata()"
)
PLACEHOLDER_URL = "driver://user:pass@localhost/dbname"
# How a hand-edited env.py fails connecting to the placeholder URL.
NO_SUCH_MODULE_FAILURE = (
    "Alembic failed with NoSuchModuleError: "
    "Can't load plugin: sqlalchemy.dialects:driver"
)
# A column every SQLite build can add without the template's batch mode.
NULLABLE_T2 = {
    "sqlmodel": "\n    t2: str | None = None",
    "sqlalchemy": "\n    t2: Mapped[str | None] = mapped_column()",
}


def _stock_env_py() -> str:
    """Alembic's stock env.py, which earlier Reflex releases wrote and never ran.

    Returns:
        The source of the stock env.py.
    """
    import alembic.config

    return Path(
        alembic.config.Config().get_template_directory(), "generic", "env.py"
    ).read_text()


def _write_custom_env(project: Path, metadata: str, url: str | None = None) -> str:
    """Replace env.py with an edited stock one, as 0.10.x users wrote by hand.

    Args:
        project: The project directory.
        metadata: The code that sets ``target_metadata``.
        url: The ``sqlalchemy.url`` to write to alembic.ini instead of the
            placeholder, if any.

    Returns:
        The source of the written env.py.
    """
    source = _stock_env_py().replace("target_metadata = None", metadata)
    (project / "alembic" / "env.py").write_text(source)
    # Without the template's render_item, revisions need sqlmodel imported.
    mako = project / "alembic" / "script.py.mako"
    mako.write_text(
        mako.read_text().replace(
            "import sqlalchemy as sa", "import sqlalchemy as sa\nimport sqlmodel"
        )
    )
    if url is not None:
        ini = project / "alembic.ini"
        ini.write_text(ini.read_text().replace(PLACEHOLDER_URL, url))
    return source


def _db_url() -> str:
    """The database URL of the project's rxconfig.py.

    Returns:
        The configured ``db_url``.
    """
    url = get_config().db_url
    assert url is not None
    return url


def _set_script_location(project: Path, script_location: str) -> None:
    """Point alembic.ini at the script directory with the given script_location.

    Args:
        project: The project directory.
        script_location: The value to write, relative or ``%(here)s``-based.
    """
    ini = project / "alembic.ini"
    text, count = re.subn(
        r"^script_location = .*$",
        f"script_location = {script_location}",
        ini.read_text(),
        flags=re.MULTILINE,
    )
    assert count == 1
    ini.write_text(text)


def _assert_env_failure_reported(
    caplog: pytest.LogCaptureFixture, expected: str
) -> None:
    """Check that the env.py failure was the one error logged, with the fix.

    Args:
        caplog: The log capture fixture.
        expected: The first line of the message, naming the failure.
    """
    (record,) = [r for r in caplog.records if r.levelno >= logging.ERROR]
    # Outside the reflex CLI the hint reaches the root logger without its markup.
    assert record.getMessage() == (
        f"{expected}\n{log.strip_markup(migrations.CUSTOM_ENV_HINT)}"
    )
    # The traceback goes to the debug log only.
    assert record.exc_info is None


@pytest.mark.parametrize(
    ("script_location", "linked"),
    [("%(here)s/alembic", False), ("alembic", False), ("%(here)s/alembic", True)],
)
def test_custom_env_failure_is_reported_with_the_fix(
    project: Path, caplog: pytest.LogCaptureFixture, script_location: str, linked: bool
):
    """A hand-edited env.py that fails is reported with the hint, not a traceback.

    The startup check logs it and lets the app start, as 0.10.x, which never ran
    env.py, did; the commands exit with status 1. env.py itself is kept. Older
    alembic versions wrote a relative script_location to alembic.ini.

    Args:
        project: The project directory.
        caplog: The log capture fixture.
        script_location: The script_location to write to alembic.ini.
        linked: Make env.py a symlink to a file outside the script directory.
    """
    _db("init")
    _set_script_location(project, script_location)
    source = _write_custom_env(project, HAND_EDITED_METADATA)
    if linked:
        shared = project.parent / "shared_env.py"
        shared.write_text(source)
        env_py = project / "alembic" / "env.py"
        env_py.unlink()
        try:
            env_py.symlink_to(shared)
        except OSError:
            pytest.skip("symlinks are not available")
    caplog.clear()

    # What `reflex run` does before serving: compile with the schema check.
    _forget_app()
    prerequisites.get_compiled_app(dry_run=True, check_if_schema_up_to_date=True)
    _assert_env_failure_reported(caplog, NO_SUCH_MODULE_FAILURE)
    caplog.clear()

    for args in (["status"], ["migrate"], ["makemigrations"]):
        result = _db(*args, exit_code=1)
        assert isinstance(result.exception, SystemExit), result.exception
        _assert_env_failure_reported(caplog, NO_SUCH_MODULE_FAILURE)
        caplog.clear()

    # `rx.model.migrate()` at module level does not stop the app from importing.
    assert reflex.model.migrate(autogenerate=True) is False
    _assert_env_failure_reported(caplog, NO_SUCH_MODULE_FAILURE)
    assert (project / "alembic" / "env.py").read_text() == source
    assert len(_versions(project)) == 1


def test_template_env_failure_is_reported_without_the_hint(
    project: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """A failure under the template env.py is an error of its own, not the hint's.

    The commands exit with status 1 and the error; `migrate()` raises it.
    """
    _db("init")

    def unreachable():
        msg = "database unreachable"
        raise RuntimeError(msg)

    monkeypatch.setattr(reflex.model, "get_engine", unreachable)
    caplog.clear()

    _db("migrate", exit_code=1)
    (message,) = _errors(caplog)
    assert "RuntimeError: database unreachable" in message
    assert "not the Reflex template" not in message
    caplog.clear()
    prerequisites.check_schema_up_to_date()
    (message,) = _errors(caplog)
    assert "database unreachable" in message
    with pytest.raises(RuntimeError, match="database unreachable"):
        reflex.model.migrate()


@pytest.mark.parametrize("orm", ["sqlmodel", "sqlalchemy"])
def test_custom_env_warns_once_that_it_is_not_the_template(
    project: Path, caplog: pytest.LogCaptureFixture, orm: str
):
    """A kept env.py that is not the template is pointed out, once per process.

    It still runs, and the process keeps the logging it set up, although the
    stock env.py applies the logging settings in alembic.ini.

    Args:
        project: The project directory.
        caplog: The log capture fixture.
        orm: Which ORM the app's models use.
    """
    _write_app(project, orm, COLUMNS[orm][0])
    _db("init")
    caplog.clear()
    prerequisites.check_schema_up_to_date()
    assert _warnings(caplog, "not the Reflex template") == []

    _write_custom_env(project, REGISTRY_METADATA, url=_db_url())
    for check in (
        lambda: _db("status"),
        prerequisites.check_schema_up_to_date,
        reflex.model.migrate,
    ):
        check()
        (warning,) = _warnings(caplog, "not the Reflex template")
        assert "reflex db init" in warning
        (record,) = [r for r in caplog.records if r.getMessage() == warning]
        assert getattr(record, "dedupe", False)
        caplog.clear()
    assert _errors(caplog) == []
    logging.getLogger("reflex.utils.migrations").warning("still logging")
    assert "still logging" in caplog.text


@pytest.mark.parametrize("orm", ["sqlmodel", "sqlalchemy"])
def test_custom_env_writes_no_empty_revision(
    project: Path, caplog: pytest.LogCaptureFixture, orm: str
):
    """Without the template's empty-revision skip, unchanged models write nothing.

    Args:
        project: The project directory.
        caplog: The log capture fixture.
        orm: Which ORM the app's models use.
    """
    caplog.set_level(logging.INFO)
    v1 = COLUMNS[orm][0]
    # Only a nullable column is added: without the template's batch mode, older
    # SQLite builds can neither alter a column nor add a NOT NULL one.
    v2 = v1 + NULLABLE_T2[orm]
    _write_app(project, orm, v1)
    _db("init")
    _write_custom_env(project, REGISTRY_METADATA, url=_db_url())

    _db("makemigrations", "--message", "nothing")
    assert "no revision was written" in caplog.text
    _db("makemigrations")
    assert reflex.model.migrate(autogenerate=True) is True
    with get_engine().connect() as connection:
        assert not reflex.model.alembic_autogenerate(connection)
    assert len(_versions(project)) == 1

    _write_app(project, orm, v2)
    _db("makemigrations", "--message", "add t2")
    assert len(_versions(project)) == 2
    script = _versions(project)[-1].read_text().split("def downgrade")[0]
    assert "add_column('thing'" in script
    assert "alter_column" not in script
    _db("migrate")
    _db("makemigrations")
    assert len(_versions(project)) == 2


def test_custom_env_import_time_autogenerate_writes_no_empty_revision(project: Path):
    """`migrate(autogenerate=True)` at module level writes nothing for unchanged models."""
    _db("init")
    _write_custom_env(project, HAND_EDITED_METADATA, url=_db_url())
    (project / APP_NAME / f"{APP_NAME}.py").write_text(
        "import reflex as rx\n\n\n"
        f"class Thing(rx.Model, table=True):\n{COLUMNS['sqlmodel'][0]}\n\n\n"
        "rx.Model.migrate(autogenerate=True)\n\n\napp = rx.App()\n"
    )
    for _ in range(3):
        _forget_app()
        # What `reflex run` does first: import the app.
        prerequisites.get_app()

    assert len(_versions(project)) == 1


def test_second_legacy_env_keeps_the_first_backup(
    project: Path, caplog: pytest.LogCaptureFixture
):
    """Replacing a stock env.py again keeps the earlier env.old, using a free name."""
    caplog.set_level(logging.INFO)
    _db("init")
    env_py = project / "alembic" / "env.py"
    alembic_dir = project / "alembic"
    first = _stock_env_py() + "\n# first\n"
    second = _stock_env_py() + "\n# second\n"
    third = _stock_env_py() + "\n# third\n"

    for source in (first, second, third):
        env_py.write_text(source)
        assert prerequisites.check_db_initialized()

    assert (alembic_dir / "env.old").read_text() == first
    assert (alembic_dir / "env.old.1").read_text() == second
    assert (alembic_dir / "env.old.2").read_text() == third
    assert "env.old.2" in caplog.text
    assert env_py.read_text() == migrations.TEMPLATE_ENV_PY.read_text()


@pytest.mark.parametrize("script_location", ["%(here)s/alembic", "alembic"])
def test_custom_env_syntax_error_is_reported_with_the_fix(
    project: Path, caplog: pytest.LogCaptureFixture, script_location: str
):
    """A hand-edited env.py that does not compile is reported with the hint.

    A SyntaxError leaves no env.py frame in the traceback, only its filename.

    Args:
        project: The project directory.
        caplog: The log capture fixture.
        script_location: The script_location to write to alembic.ini.
    """
    _db("init")
    _set_script_location(project, script_location)
    source = _write_custom_env(project, REGISTRY_METADATA, url=_db_url())
    source += "\ndef broken(:\n"
    (project / "alembic" / "env.py").write_text(source)
    with pytest.raises(SyntaxError) as error:
        compile(source, "env.py", "exec")
    caplog.clear()

    _db("migrate", exit_code=1)

    _assert_env_failure_reported(
        caplog, f"Alembic failed with SyntaxError: {error.value}"
    )


def _write_failing_revision(project: Path, name: str = "f00d_broken.py") -> None:
    """Add a revision script on top of the initial one whose upgrade raises.

    Args:
        project: The project directory.
        name: The revision script's file name.
    """
    (initial,) = _versions(project)
    down = initial.name.partition("_")[0]
    (project / "alembic" / "versions" / name).write_text(
        f'revision = "f00d"\ndown_revision = "{down}"\n'
        "branch_labels = None\ndepends_on = None\n\n\n"
        "def upgrade():\n    sa.Column('note')\n\n\n"
        "def downgrade():\n    pass\n"
    )


@pytest.mark.parametrize(
    ("custom", "name", "linked"),
    [
        (False, "f00d_broken.py", False),
        (True, "f00d_broken.py", False),
        (True, "env.py", False),
        (True, "f00d_broken.py", True),
    ],
)
def test_revision_script_failure_keeps_its_traceback(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    custom: bool,
    name: str,
    linked: bool,
):
    """A failing revision script is logged with its traceback and without the hint.

    The fault is in the script, under either env.py, so moving env.py aside
    would not help, even when the script is itself named env.py or alembic.ini
    is reached through a symlink, while alembic loads revisions by real path.

    Args:
        project: The project directory.
        monkeypatch: The monkeypatch fixture.
        caplog: The log capture fixture.
        custom: Run the revision under a working hand-edited env.py.
        name: The revision script's file name.
        linked: Point ALEMBIC_CONFIG at alembic.ini through a symlinked directory.
    """
    _db("init")
    if custom:
        _write_custom_env(project, REGISTRY_METADATA, url=_db_url())
    if linked:
        link = project.parent / "link"
        try:
            link.symlink_to(project, target_is_directory=True)
        except OSError:
            pytest.skip("symlinks are not available")
        monkeypatch.setenv(environment.ALEMBIC_CONFIG.name, str(link / "alembic.ini"))
    _write_failing_revision(project, name)
    caplog.clear()

    _db("migrate", exit_code=1)

    (record,) = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert "NameError" in record.getMessage()
    assert "not the Reflex template" not in record.getMessage()
    assert record.exc_info is not None
    assert str(Path("versions", name)) in caplog.text
