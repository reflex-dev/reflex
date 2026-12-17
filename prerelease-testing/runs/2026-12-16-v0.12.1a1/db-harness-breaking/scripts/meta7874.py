"""#7874 probe: build module files for a scenario, import them, call ModelRegistry.get_metadata().

usage: EXPECT_VENV=new python -I meta7874.py <scenario> <workdir>
"""
import importlib, os, sys, textwrap, pathlib, shutil, warnings
warnings.simplefilter("ignore")
import reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
from reflex.model import ModelRegistry

scen, wd = sys.argv[1], pathlib.Path(sys.argv[2]) / sys.argv[1]
shutil.rmtree(wd, ignore_errors=True); (wd / "pkg").mkdir(parents=True)
(wd / "pkg" / "__init__.py").write_text("")
sys.path.insert(0, str(wd))

def mod(name, src):
    p = wd / (name.replace(".", "/") + ".py"); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(src)); importlib.invalidate_caches()

SA_BASE = """
import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
class Base(DeclarativeBase):
    pass
"""
def run():
    if scen == "single_rx":
        mod("pkg.m", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        import pkg.m
    elif scen == "rx_plus_sa_distinct":
        mod("pkg.a", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        mod("pkg.b", SA_BASE + "class Thing(Base):\n    __tablename__='thing'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        import pkg.a, pkg.b
    elif scen == "rx_plus_sa_same":
        mod("pkg.a", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        mod("pkg.b", SA_BASE + "class Thing(Base):\n    __tablename__='item'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        import pkg.a, pkg.b
    elif scen == "two_sa_bases_distinct":
        mod("pkg.a", SA_BASE + "class A(Base):\n    __tablename__='a'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        mod("pkg.b", SA_BASE + "class B(Base):\n    __tablename__='b'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        import pkg.a, pkg.b
    elif scen == "two_sa_bases_same":
        mod("pkg.a", SA_BASE + "class A(Base):\n    __tablename__='dup'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        mod("pkg.b", SA_BASE + "class B(Base):\n    __tablename__='dup'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        import pkg.a, pkg.b
    elif scen == "two_sa_bases_same_name_diff_schema":
        mod("pkg.a", SA_BASE + "class A(Base):\n    __tablename__='dup'\n    __table_args__={'schema':'s1'}\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        mod("pkg.b", SA_BASE + "class B(Base):\n    __tablename__='dup'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        import pkg.a, pkg.b
    elif scen == "sqlmodel_multi_module_and_plain_sqlmodel":
        mod("pkg.a", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        mod("pkg.b", "import sqlmodel\nclass Other(sqlmodel.SQLModel, table=True):\n    id: int | None = sqlmodel.Field(default=None, primary_key=True)\n")
        mod("pkg.c", "import reflex as rx\nclass Custom(rx.Model, table=True):\n    __tablename__ = 'custom_tbl'\n    v: int = 0\n")
        import pkg.a, pkg.b, pkg.c
    elif scen == "sa_inheritance":
        mod("pkg.a", SA_BASE + textwrap.dedent("""
            class Emp(Base):
                __tablename__='emp'
                id: Mapped[int] = mapped_column(primary_key=True)
                kind: Mapped[str]
                __mapper_args__={'polymorphic_on':'kind','polymorphic_identity':'emp'}
            class Mgr(Emp):
                __mapper_args__={'polymorphic_identity':'mgr'}
            class Eng(Emp):
                __tablename__='eng'
                id: Mapped[int] = mapped_column(sa.ForeignKey('emp.id'), primary_key=True)
                __mapper_args__={'polymorphic_identity':'eng'}
        """))
        mod("pkg.b", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        import pkg.a, pkg.b
    elif scen == "shared_metadata_two_bases":
        mod("pkg.md", "import sqlalchemy as sa\nMD = sa.MetaData()\n")
        mod("pkg.a", "from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column\nfrom pkg.md import MD\nclass B1(DeclarativeBase):\n    metadata = MD\nclass A(B1):\n    __tablename__='a'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        mod("pkg.b", "from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column\nfrom pkg.md import MD\nclass B2(DeclarativeBase):\n    metadata = MD\nclass B(B2):\n    __tablename__='b'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        mod("pkg.c", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        import pkg.a, pkg.b, pkg.c
    elif scen == "imported_twice_two_paths":
        # same file reachable as pkg.models and as top-level `models` (wd/pkg on sys.path too)
        mod("pkg.models", SA_BASE + "class A(Base):\n    __tablename__='a'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        mod("pkg.r", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        sys.path.insert(0, str(wd / "pkg"))
        import pkg.models, models, pkg.r  # noqa
    elif scen in ("reload_sa", "reload_sa_registered", "reload_sa_renamed_registered"):
        mod("pkg.a", SA_BASE + "class A(Base):\n    __tablename__='a'\n    id: Mapped[int] = mapped_column(primary_key=True)\n")
        mod("pkg.r", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        import pkg.a, pkg.r
        if scen != "reload_sa":
            ModelRegistry.register(pkg.a.Base)
        print("first:", sorted(ModelRegistry.get_metadata().tables))
        ModelRegistry._metadata = None
        if scen == "reload_sa_renamed_registered":
            mod("pkg.a", SA_BASE.replace("class Base", "class NewBase") + "class A(NewBase):\n    __tablename__='a'\n    id: Mapped[int] = mapped_column(primary_key=True)\n    extra: Mapped[int | None]\n")
        else:
            mod("pkg.a", SA_BASE + "class A(Base):\n    __tablename__='a'\n    id: Mapped[int] = mapped_column(primary_key=True)\n    extra: Mapped[int | None]\n")
        importlib.reload(pkg.a)
        if scen != "reload_sa":
            ModelRegistry.register(getattr(pkg.a, "NewBase", None) or pkg.a.Base)
    elif scen == "reload_rx_model":
        mod("pkg.a", "import reflex as rx\nclass Item(rx.Model, table=True):\n    name: str\n")
        import pkg.a
        print("first:", sorted(ModelRegistry.get_metadata().tables))
        ModelRegistry._metadata = None
        importlib.reload(pkg.a)
    else:
        raise SystemExit("unknown scenario")
    md = ModelRegistry.get_metadata()
    print("tables:", sorted(md.tables), "cols(a):", sorted(md.tables["a"].c.keys()) if "a" in md.tables else "-")

try:
    run()
except Exception as e:
    print("ERROR", type(e).__name__, str(e).replace(str(wd), "<wd>")[:400])
