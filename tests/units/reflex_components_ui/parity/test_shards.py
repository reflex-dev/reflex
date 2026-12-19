"""Tests for the shards of a parity run."""

from pathlib import Path

import pytest
import yaml
from ui_parity import shards
from ui_parity.components import CONTRACTS, MATRICES

REPO_ROOT = Path(__file__).resolve().parents[4]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "integration_tests.yml"
# What a CI job may take for the build and its shard's matrices, in seconds:
# test_ui_parity.py's budget.
BUDGET = 900.0
COMPONENTS = list(dict.fromkeys([*MATRICES, *CONTRACTS]))


def test_every_matrix_is_in_exactly_one_shard():
    planned = shards.plan(list(MATRICES), shards.load().matrices, shards.COUNT)
    assert len(planned) == shards.COUNT
    assert sorted(name for shard in planned for name in shard) == sorted(MATRICES)


def test_every_component_is_recorded():
    assert sorted(shards.load().matrices) == sorted(MATRICES)


def test_each_shard_fits_the_budget_by_the_recorded_seconds():
    recorded = shards.load()
    planned = shards.plan(list(MATRICES), recorded.matrices, shards.COUNT)
    totals = [
        recorded.build + sum(recorded.matrices[name] for name in shard)
        for shard in planned
    ]
    assert max(totals) <= BUDGET, totals


def test_the_workflow_runs_every_shard():
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    job = jobs["ui-parity"]
    assert job["strategy"]["matrix"]["shard"] == list(range(1, shards.COUNT + 1))
    assert job["env"]["UI_PARITY_SHARD"] == f"${{{{ matrix.shard }}}}/{shards.COUNT}"


def test_plan_puts_the_longest_first_where_least_runs():
    seconds = {"a": 10.0, "b": 9.0, "c": 6.0, "d": 4.0, "e": 1.0}
    # a (10) and b (9) open the shards; c joins b (15), d joins a (14), and
    # e joins a (15). Each shard keeps the order it was given.
    assert shards.plan(["e", "d", "c", "b", "a"], seconds, 2) == [
        ["e", "d", "a"],
        ["c", "b"],
    ]


def test_plan_counts_an_unrecorded_component_as_the_mean():
    seconds = {"a": 10.0, "b": 2.0}
    # "new" counts 6 s: after a (10) and new (6) the shards hold 10 and 6.
    assert shards.plan(["a", "b", "new"], seconds, 2) == [["a"], ["b", "new"]]


def test_plan_of_one_shard_is_every_component():
    assert shards.plan(["b", "a"], {}, 1) == [["b", "a"]]


def test_plan_needs_a_shard():
    with pytest.raises(ValueError) as error:
        shards.plan(["a"], {}, 0)
    assert str(error.value) == "a run splits into at least 1 shard, not 0"


def test_parse():
    assert shards.parse("2/3") == (2, 3)


@pytest.mark.parametrize("value", ["0/3", "4/3", "1", "a/b", "-1/3", "1/3/4"])
def test_parse_refuses(value: str):
    with pytest.raises(ValueError) as error:
        shards.parse(value)
    assert str(error.value) == (
        f"a shard is <index>/<count> with 1 <= index <= count, not {value!r}"
    )


def test_selected_is_every_component_without_a_shard(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv(shards.ENV, raising=False)
    assert shards.selected(COMPONENTS) == COMPONENTS


def test_selected_is_the_shards_components(monkeypatch: pytest.MonkeyPatch):
    planned = shards.plan(COMPONENTS, shards.load().matrices, 3)
    picked = []
    for index in (1, 2, 3):
        monkeypatch.setenv(shards.ENV, f"{index}/3")
        picked.append(shards.selected(COMPONENTS))
    assert picked == planned


def test_built_adds_the_page_the_harness_drives():
    assert shards.built(["button"], ["box", "button", "badge"]) == ["box", "button"]
    assert shards.built(["badge", "box"], ["box", "button", "badge"]) == [
        "box",
        "badge",
    ]


def test_seconds_round_trip(tmp_path: Path):
    path = tmp_path / "seconds.json"
    timings = {"build": 120.04, "chromium/button": 30.06, "firefox/button": 50.0}
    shards.save(shards.from_timings(timings), path)
    assert path.read_text(encoding="utf-8") == (
        '{\n  "build": 120.0,\n  "matrices": {\n    "button": 30.1\n  }\n}\n'
    )
    assert shards.load(path) == shards.Recorded(build=120.0, matrices={"button": 30.1})
