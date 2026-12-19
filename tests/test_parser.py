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


def test_baps2_parser_reads_rendered_standings():
    files = ROOT / "parser/input/contest_files"
    teams, warnings, problems = get_parser("BAPS2").parse(
        [files / "ICPC26 - Page 1.html", files / "ICPC26 - Page 2.html"]
    )
    assert warnings == []
    assert problems == 11
    assert len(teams) == 286
    first = teams[0]
    assert (first.rank, first.name, first.solved, first.penalty, first.first_solve_count) == (
        1, "Jyotichashi", 8, 820, 3,
    )
    assert first.institution == "RAJSHAHI UNIVERSITY OF ENGINEERING & TECHNOLOGY"
    assert teams[200].rank == 201
    assert sum(team.first_solve_count for team in teams) == 8


def _baps2_cell(title: str | None) -> str:
    return f'<td><div title="{title}">x</div></td>' if title else "<td><div>·</div></td>"


def _baps2_row(rank: int, name: str, solved: int, penalty: int, *titles: str | None) -> str:
    return (
        f"<tr><td><span>{rank}</span></td>"
        f"<td><div><div>{name}</div><div>Some University</div></div></td>"
        f"<td><span>{solved}</span></td><td>{penalty}</td>"
        + "".join(_baps2_cell(title) for title in titles) + "</tr>"
    )


def _baps2_page(*rows: str, pinned: str = "") -> str:
    head = "<table><thead><tr><th>#</th><th>Team</th><th>Solved</th><th>Penalty</th><th>A</th><th>B</th></tr></thead></table>"
    skeleton = '<tr aria-hidden="true"><td></td><td></td><td></td><td></td></tr>'
    body = f"<table><tbody>{''.join(rows)}</tbody></table>"
    footer = f"<table><tbody>{pinned}</tbody></table>" if pinned else ""
    return f"<html><body>{head}{body if rows else '<table><tbody>' + skeleton + '</tbody></table>'}{footer}</body></html>"


def test_baps2_parser_trusts_only_the_earliest_star():
    reader = _baps2_row(
        2, 'Second <span>you</span>', 1, 50, "solved on attempt 1 at 50 min", None,
    )
    page_one = _baps2_page(
        _baps2_row(1, "First", 2, 40, "First to solve — solved on attempt 1 at 10 min", "solved on attempt 1 at 30 min"),
        reader,
        pinned=reader,
    )
    # A page's own earliest solve may be starred although an earlier page solved it first.
    page_two = _baps2_page(
        _baps2_row(201, 'Late <span>banned</span>', 1, 20, None, "First to solve — solved on attempt 1 at 20 min"),
        _baps2_row(202, "Later", 1, 25, "First to solve — solved on attempt 1 at 25 min", "2 unsuccessful attempts"),
    )
    with tempfile.TemporaryDirectory() as directory:
        paths = [Path(directory) / "page 1.html", Path(directory) / "page 2.html"]
        for path, page in zip(paths, [page_one, page_two]):
            path.write_text(page, encoding="utf-8")
        teams, warnings, problems = get_parser("BAPS2").parse(paths)
    assert warnings == []
    assert problems == 2
    assert [(team.rank, team.name, team.first_solve_count) for team in teams] == [
        (1, "First", 1), (2, "Second", 0), (201, "Late", 1), (202, "Later", 0),
    ]


def test_baps2_parser_rejects_a_page_saved_before_it_loaded():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "page.html"
        path.write_text(_baps2_page(), encoding="utf-8")
        try:
            get_parser("BAPS2").parse([path])
        except ValueError as error:
            assert "after the board loads" in str(error)
            return
    raise AssertionError("A page with only loading rows must not parse")
