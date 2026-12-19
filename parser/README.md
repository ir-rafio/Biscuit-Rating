# Parser

Turns saved standings HTML into contests and saves them with the `contests`
module, which owns the contest format.

```text
input/contests.json + input/options.json + input/contest_files/*.html
-> output/contests/<contest-id>.json + output/manifest.json
```

## Files

- `parsers.py`: the `Parser` interface, the `BAPS`, `BAPS2`, `PROGSITY`, and `TOPH` parsers, and the
  parser registry
- `service.py`: `run()` parses the contests whose sources changed
- `input/contests.json`: each contest's name, date, standings files, and parser
- `input/options.json`: `fail_on_warnings` stops on any unparseable row
- `input/contest_files/`: saved standings HTML
- `output/contests/`: parsed contests
- `output/manifest.json`: source hashes, parser versions, and parse statistics

## Parsers

- `BAPS`: the old BAPS standings (pages link to `bapsoj.org`), kept for
  contests saved before the site changed
- `BAPS2`: the current BAPS standings, a single-page app (`<title>` ends in
  `· BAPSOJ`). Save the rendered page after the board loads; the server sends
  an empty shell. The board is paged at 200 teams, so save every page. A
  first-solve star counts only if no page has an earlier solve of that
  problem, because some builds star each page's earliest solve.
- `PROGSITY`: Progsity standings (a `role="row"` grid, not a `<table>`;
  save the page after the standings load)
- `TOPH`: Toph standings, detecting the older and current layouts per row

Every parseable row is kept. Unofficial ranks such as `*` are stored as `null`.
A contest is reparsed only when its files, parser, parser `version`, or date
change. Bump a parser's `version` after changing its output.

To add a parser, subclass `Parser`, implement `parse_row()`, override `rows()`
if the standings are not a `<table>`, and register it in `PARSERS`.
