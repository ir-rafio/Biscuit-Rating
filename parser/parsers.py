import re
from abc import ABC, abstractmethod
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from contests import Team


class Parser(ABC):
    # Bump when a parser's output changes, so stored contests are reparsed.
    version = 2

    def parse(self, filepaths: list[Path]) -> tuple[list[Team], list[str], int]:
        """Teams, warnings, and the number of problems (one column each after
        rank, team, and result)."""
        teams: list[Team] = []
        warnings: list[str] = []
        problems = 0
        for filepath in filepaths:
            with filepath.open(encoding="utf-8") as file:
                soup = BeautifulSoup(file.read(), "html.parser")
            for row_number, cells in self.rows(soup, filepath):
                problems = max(problems, len(cells) - 3)
                try:
                    teams.append(self.parse_row(cells))
                except Exception as error:
                    warnings.append(f"{filepath.name}: row {row_number}: {type(error).__name__}: {error}")
        return teams, warnings, problems

    def rows(self, soup: BeautifulSoup, filepath: Path):
        """(row number, cells) of each standings row with at least rank, team, and result."""
        table = soup.find("table")
        if table is None:
            raise ValueError(f"No standings table found in {filepath}")
        for row_number, row in enumerate(table.find_all("tr")[1:], start=2):
            cells = row.find_all("td")
            if len(cells) >= 3:
                yield row_number, cells

    @abstractmethod
    def parse_row(self, cells: list[Tag]) -> Team:
        raise NotImplementedError


class BapsParser(Parser):
    def parse_row(self, cells: list[Tag]) -> Team:
        solved_text = cells[2].get_text(strip=True)
        institution = cells[1].find("div")
        return Team(
            rank=_optional_rank(cells[0].get_text(strip=True)),
            name=cells[1].find("strong").get_text(strip=True),
            institution=(institution.get_text(strip=True) if institution else "").upper(),
            solved=int(re.search(r"(\d+)", solved_text).group(1)),
            penalty=int(re.search(r"\((\d+)\)", solved_text).group(1)),
            first_solve_count=sum(
                1 for cell in cells[3:]
                if cell.find("div", style=re.compile(r"animation:.*shine.*"))
            ),
        )


class Baps2Parser(Parser):
    """The current BAPSOJ standings, a single-page app. The saved file must be
    the rendered page, saved after the board loads: the server sends an empty
    shell. Columns are rank, team (name over institution), solved, penalty,
    then one per problem; each problem cell says its result in its title, such
    as "First to solve — solved on attempt 1 at 44 min".

    The board is paged, 200 teams a page. Some builds mark a page's earliest
    solve of each problem as first, so a star counts only if no page has an
    earlier solve of that problem."""

    def parse(self, filepaths: list[Path]) -> tuple[list[Team], list[str], int]:
        rows: list[tuple[Team, list[tuple[int, bool]]]] = []
        warnings: list[str] = []
        problems = 0
        for filepath in filepaths:
            with filepath.open(encoding="utf-8") as file:
                soup = BeautifulSoup(file.read(), "html.parser")
            for row_number, cells in self.rows(soup, filepath):
                problems = max(problems, len(cells) - 4)
                try:
                    rows.append((self.parse_row(cells), [_baps2_solve(cell) for cell in cells[4:]]))
                except Exception as error:
                    warnings.append(f"{filepath.name}: row {row_number}: {type(error).__name__}: {error}")

        earliest: dict[int, int] = {}
        for _, solves in rows:
            for problem, (minute, _) in enumerate(solves):
                if minute >= 0:
                    earliest[problem] = min(earliest.get(problem, minute), minute)
        for team, solves in rows:
            team.first_solve_count = sum(
                1 for problem, (minute, starred) in enumerate(solves)
                if starred and minute == earliest[problem]
            )
        return [team for team, _ in rows], warnings, problems

    def rows(self, soup: BeautifulSoup, filepath: Path):
        # The head row is a table of its own. The first table with a body is
        # the board; a later one pins the signed-in reader's own row again.
        table = next((table for table in soup.find_all("table") if table.find("tbody")), None)
        if table is None:
            raise ValueError(f"No standings table found in {filepath}")
        rows = [row for row in table.find("tbody").find_all("tr") if not row.get("aria-hidden")]
        if not rows:
            raise ValueError(f"No standings rows in {filepath}: save the page after the board loads")
        for row_number, row in enumerate(rows, start=1):
            cells = row.find_all("td")
            if len(cells) >= 4:
                yield row_number, cells

    def parse_row(self, cells: list[Tag]) -> Team:
        name_element, institution = cells[1].find("div").find_all("div", recursive=False)[:2]
        # A signed-in reader's row carries a "you" badge, a banned team a
        # "banned" one; both are spans beside the name.
        name = "".join(
            child.get_text() for child in name_element.children
            if not (isinstance(child, Tag) and child.name == "span")
        ).strip()
        return Team(
            rank=_optional_rank(cells[0].get_text(strip=True)),
            name=name,
            institution=institution.get_text(strip=True).upper(),
            solved=int(cells[2].get_text(strip=True)),
            penalty=int(cells[3].get_text(strip=True)),
            first_solve_count=0,
        )


def _baps2_solve(cell: Tag) -> tuple[int, bool]:
    """(the minute it was solved, or -1 if unsolved; whether it is starred)."""
    result = cell.find(attrs={"title": True})
    title = result.get("title", "") if result else ""
    match = re.search(r"solved on attempt \d+ at (\d+) min", title)
    return (int(match.group(1)) if match else -1), title.startswith("First to solve")


class TophParser(Parser):
    """Detects and parses both the older and the current Toph layouts."""

    def parse_row(self, cells: list[Tag]) -> Team:
        team_cell = cells[1]
        result_cell = cells[2]
        institution = team_cell.find("div", class_="adjunct")
        penalty_element = result_cell.find("div", class_="adjunct")
        penalty_text = penalty_element.get("data-tippy-content", "") if penalty_element else ""
        penalty_match = re.search(r"Penalty:\s*(\d+)", penalty_text)
        current_layout = team_cell.find("div", class_="d-flex") is not None
        return Team(
            rank=_optional_rank(cells[0].get_text(strip=True)),
            name=self._team_name(team_cell, current_layout),
            institution=(institution.get_text(strip=True) if institution else "").upper(),
            solved=int(result_cell.find("strong").get_text(strip=True)),
            penalty=int(penalty_match.group(1)) if penalty_match else 0,
            first_solve_count=self._first_solve_count(cells[3:], current_layout),
        )

    def _team_name(self, team_cell: Tag, current_layout: bool) -> str:
        if not current_layout:
            return team_cell.contents[0].strip()
        container = team_cell.find("div", class_="d-flex")
        name_element = container.find("div") if container else None
        return name_element.contents[0].strip() if name_element else ""

    def _first_solve_count(self, cells: list[Tag], current_layout: bool) -> int:
        if current_layout:
            return sum(
                1 for cell in cells
                if cell.find("use") and "#star" in (
                    cell.find("use").get("href") or cell.find("use").get("xlink:href") or ""
                )
            )
        return sum(
            1 for cell in cells
            if cell.find("img", class_="icon green")
            and cell.find("img", class_="icon green").get("data-tippy-content") == "First to Solve"
        )


class ProgsityParser(Parser):
    """Progsity standings: a grid of role="row" elements, one role="cell" per
    rank, team, result, and problem. CSS module class names carry a hash
    suffix, so they are matched by prefix."""

    def rows(self, soup: BeautifulSoup, filepath: Path):
        rows = soup.find_all(attrs={"role": "row"})
        if not rows:
            raise ValueError(f"No standings rows found in {filepath}")
        for row_number, row in enumerate(rows[1:], start=2):
            cells = row.find_all(attrs={"role": "cell"})
            if len(cells) >= 3:
                yield row_number, cells

    def parse_row(self, cells: list[Tag]) -> Team:
        team_cell, result_cell = cells[1], cells[2]
        institution = team_cell.select_one("p > span.truncate")
        penalty_text = _by_class(result_cell, "span", "standings-looks_pn__").get_text(strip=True)
        return Team(
            rank=_optional_rank(cells[0].get_text(strip=True)),
            name=_by_class(team_cell, "div", "standings-looks_nm__").get_text(strip=True),
            institution=(institution.get_text(strip=True) if institution else "").upper(),
            solved=int(_by_class(result_cell, "b", "standings-looks_sv__").get_text(strip=True)),
            penalty=int(penalty_text) if penalty_text.isdigit() else 0,
            first_solve_count=sum(1 for cell in cells[3:] if cell.find(attrs={"data-state": "first"})),
        )


PARSERS: dict[str, Parser] = {
    "BAPS": BapsParser(),
    "BAPS2": Baps2Parser(),
    "PROGSITY": ProgsityParser(),
    "TOPH": TophParser(),
}


def get_parser(name: str) -> Parser:
    try:
        return PARSERS[name.upper()]
    except KeyError as error:
        raise ValueError(f"Unknown parser: {name}") from error


def _by_class(element: Tag, name: str, prefix: str) -> Tag:
    found = element.find(name, class_=lambda classes: classes and classes.startswith(prefix))
    if found is None:
        raise ValueError(f"No <{name}> with class {prefix}*")
    return found


def _optional_rank(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None
