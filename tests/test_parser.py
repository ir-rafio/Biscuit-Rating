import json
import tempfile
from pathlib import Path

from parser import run
from parser.parsers import Parser, get_parser


ROOT = Path(__file__).resolve().parents[1]


def test_parser_model_is_abstract():
    try:
        Parser()
    except TypeError:
        return
    raise AssertionError("Parser must be abstract")


def test_parser_generates_and_reuses_contest_database():
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory)
        count = len(json.loads((ROOT / "parser/input/contests.json").read_text())["contests"])
        first = run(ROOT / "parser/input", output)
        second = run(ROOT / "parser/input", output)
        assert first == {"parsed": count, "skipped": 0}
        assert second == {"parsed": 0, "skipped": count}
        assert len(list((output / "contests").glob("*.json"))) == count
        assert not (output / "contests.json").exists()


def test_toph_parser_detects_supported_layouts():
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory)
        run(ROOT / "parser/input", output)
        legacy = (output / "contests" / "cuet-2024.json").read_text()
        current = (output / "contests" / "ndub-2026.json").read_text()
        assert '"parser": "TOPH"' in legacy
        assert '"parser": "TOPH"' in current



def test_progsity_parser_reads_grid_standings():
    files = ROOT / "parser/input/contest_files"
    teams, warnings, problems = get_parser("PROGSITY").parse(
        [files / "MU26 - Page 1.html", files / "MU26 - Page 2.html"]
    )
    assert warnings == []
    assert problems == 11
    assert len(teams) == 105
    first = teams[0]
    assert (first.rank, first.name, first.solved, first.penalty, first.first_solve_count) == (
        1, "BUET_Silver_hawks", 6, 966, 2,
    )
    assert first.institution == "BANGLADESH UNIVERSITY OF ENGINEERING AND TECHNOLOGY"
    assert (teams[-1].solved, teams[-1].penalty) == (0, 0)
    assert sum(team.first_solve_count for team in teams) == 6
