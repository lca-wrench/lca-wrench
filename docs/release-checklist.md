# Release checklist

What to check before a release. Each step that leaves this computer (push, pull request, tag, release, upload) is
decided separately; nothing here runs by itself.

## Version and dates

- [ ] The version is the same in `lca_wrench/__init__.py`, `pyproject.toml`, `CITATION.cff`, `README.md` (two places)
  and the newest version heading of `CHANGELOG.md`. `tests/test_release_metadata.py` checks this.
- [ ] An "Unreleased" section at the top of `CHANGELOG.md` gets the version (or goes into its section).
- [ ] `date-released` in `CITATION.cff` is the day of the release. GitHub and Zenodo read it for the citation.
- [ ] `CHANGELOG.md` lists everything since the last release.

## Checks

- [ ] The GitHub workflow `test` ([ci.md](ci.md)) is green on the release commit: installation from the packages,
  the known result, ruff and all tests (browser tests in Chromium, on macOS also WebKit) and the update from the last
  release, on Linux, Windows and macOS. Locally, `./check.sh` runs lint and tests.
- [ ] For a large release only (new Brightway version, installers, calculation engine, import sources, a major
  feature): Stephan's manual test with real data, see "Manual tests" in [ci.md](ci.md).
- [ ] `scripts/validate.py` has run on the release on macOS, and its report is in `docs/validation.md`.

## Packages

- [ ] `pack_mac.sh` (signed and notarized), `pack_linux.sh` and `pack_windows.sh` built from the release commit. The
  CI installs and updates the unsigned packages on each system; the signed Mac installer app with its dialogs is tried
  by hand.

## Open for 0.2.0 (as of 2026-12-13)

0.1.1 was prepared but never released: 0.2.0 is the next release after 0.1.0, and its changelog covers everything
since then, the fixes of 0.1.1 included. Version, changelog, `CITATION.cff` and README are set for 0.2.0.

- Merged into `main` (7d8be0f): #6 (fde3a5d: editing methods, moving a model to another background, single scores,
  databases written from outside read completely; #2 and #3 count as merged with it), #7 (76a8de3: climate over time
  with dynamic_characterization 2.0.1 and matplotlib in the lock, the supply chain a step down, the result tabs in
  their new order), #9 (20c0653: "Add a database …" as large and green as "Apply", ruff pinned to 0.17.7), #10
  (fef1f4e: the docs brought up to date, the supply chain starts at the product again after an edit), #11 (d36238f:
  single scores count factors by location, a method changed from outside is calculated anew), #8 (4a66777: HESTIA's
  crops on BAFU 2026 or linked to ecoinvent 3.13) and #12 (7d8be0f: the common methods' units compared and BAFU's
  names found, docs/validation.md against publications and five studies, the tour in 17 steps). HESTIA was planned for
  the release after 0.2.0 and is part of 0.2.0 (decided on 2026-12-13); its changelog entries are under New. No new
  dependency since 20c0653.
- The GitHub workflow passed on Linux, Windows and macOS on the pull requests' last commits: #8 on feb9301, #12 on
  7e2bf79, #11 on d36238f also on `main`. On `main` after the merges (4a66777, 7d8be0f) it was still running when
  this was written. The full test suite passed locally on 7d8be0f (418 tests, browser tests in Chrome). The commit
  that sets the date runs all jobs once more; a macOS job without a runner is re-run (see [ci.md](ci.md)).
- `CITATION.cff` still says `date-released: "2026-12-07"`, the day the release was prepared: set it to the actual day.
- `docs/validation.md`: `scripts/validate.py` ran on macOS on 7d8be0f (2026-12-13): the values of the candidate
  64b47f5 in every case, residual 1.8e-15. Earlier: the runs on Windows (4a471b7, 18798a8), all cases within the
  bounds. Open, if wanted: Linux and Windows on the release commit; the release commit itself changes only the date
  and docs after 7d8be0f.
- The premise environment: `lca_wrench/premise-requirements.txt` pins bw2data 4.8 and deepdiff 8.6.2 like the app (it
  had bw2data 4.7, which brought deepdiff 7.0.1; see `notes/2026-11-22-bw2data-4.8-fuer-stephan.md`), and an
  environment set up earlier is brought up to date at the next scenario job. The pins resolve on Windows, Linux and
  macOS (uv, Python 3.12). Open: one real premise run with ecoinvent (Stephan), in a test copy of a project.
- A large release (several products, factors by location, single scores, open data, climate over time, HESTIA):
  Stephan's manual test with real data, see "Manual tests" in [ci.md](ci.md). For HESTIA: the prepared file of
  2026-04-30 imported into a test copy of a project with BAFU 2026, and into one with ecoinvent 3.13 cut-off (the
  link table), a product calculated, "Other database" and "Move to this background" tried once.
- HESTIA's prepared file is downloaded in the app from the release `hestia-2026-04-30` of
  `stephan-pfister/lca-wrench-site-data` (`hestia.DOWNLOAD`, size and checksum of the file tested). Before the tag:
  that release published with the file and its README, and "Download" in the dialog tried once.
- Then the tag `v0.2.0` on the release commit, and the packages built from it, the Mac app signed and notarized.
