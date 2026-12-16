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

## Open for 0.2.0 (as of 2026-12-16)

0.1.1 was prepared but never released: 0.2.0 is the next release after 0.1.0, and its changelog covers everything
since then, the fixes of 0.1.1 included. Version, changelog, `CITATION.cff` and README are set for 0.2.0.

- Merged into `main` up to 7d8be0f: #6 (fde3a5d: editing methods, moving a model to another background, single
  scores, databases written from outside read completely; #2 and #3 count as merged with it), #7 (76a8de3: climate
  over time with dynamic_characterization 2.0.1 and matplotlib in the lock, the supply chain a step down, the result
  tabs in their new order), #9 (20c0653: "Add a database …" as large and green as "Apply", ruff pinned to 0.17.7),
  #10 (fef1f4e: the docs brought up to date, the supply chain starts at the product again after an edit), #11
  (d36238f: single scores count factors by location, a method changed from outside is calculated anew), #8 (4a66777:
  HESTIA's crops on BAFU 2026 or linked to ecoinvent 3.13) and #12 (7d8be0f: the common methods' units compared and
  BAFU's names found, docs/validation.md against publications and five studies, the tour in 17 steps). HESTIA was
  planned for the release after 0.2.0 and is part of 0.2.0 (decided on 2026-12-13); its changelog entries are under
  New.
- Merged since, up to cfdf7ad (the candidate): #14 (80739ec: no passenger-car results on ecoinvent 3.7.1 in
  validation.md), #13 (1c63305: HESTIA in the changelog, the macOS validation of `main`, this checklist), #15
  (35df4b1: HESTIA's prepared file downloaded in the app) and #16 (cfdf7ad: the uncertainty and sensitivity analyses
  on BAFU 2026, whose 2,833 lognormals with σ 0 count as fixed; the button "Uncertainty" in Result; the names in "What
  drives the spread?" from the job's own project). #16 fixes what Stephan's manual test of the installed candidate
  23b45cc found on BAFU 2026 (2026-12-14). No new dependency since 20c0653; the deterministic calculation (engine,
  analysis, factors by location, methods) is unchanged since 7d8be0f.
- Merged after the candidate: #18 (8735b53, 2026-12-16: HESTIA in two variants, with PEF rules and with the on-farm
  emissions as HESTIA reports them, each with a caution and a link to the script that made it; a second prepared file
  `hestia-2026-04-30-original` and its link table to ecoinvent 3.13). It is not in `v0.2.0-rc1`. Its changelog entry
  is under "Unreleased": the release commit moves it into 0.2.0, or 0.2.0 is released from a commit before it.
- The GitHub workflow passed on Linux, Windows and macOS on the pull requests' last commits: #15 on 23b45cc and #16 on
  a5f9f89 (7 of 7 jobs each), on `main` on 35df4b1 (#15 merged), and on cfdf7ad (7 of 7, 2026-12-14): the macOS jobs
  ended "cancelled" without a runner and passed when re-run (install and test on the third attempt, the update on the
  fourth; see [ci.md](ci.md)). On 8735b53 (#18 merged): Linux and Windows passed, both macOS jobs "cancelled" without
  a runner, to be re-run. Locally: 426 tests (browser tests in Chrome) on #15 with the uncertainty change of #16, then
  `tests/test_montecarlo.py` and `tests/test_regional.py` (45) after the names fix.
- `CITATION.cff` still says `date-released: "2026-12-07"`, the day the release was prepared: set it to the actual day
  in the release commit of 0.2.0.
- `docs/validation.md`: `scripts/validate.py` ran on macOS on 7d8be0f (2026-12-13): the values of the candidate
  64b47f5 in every case, residual 1.8e-15. Earlier: the runs on Windows (4a471b7, 18798a8), all cases within the
  bounds. The calculation it checks is unchanged up to cfdf7ad (see above). Open, if wanted: Linux and Windows on the
  release commit.
- The premise environment: `lca_wrench/premise-requirements.txt` pins bw2data 4.8 and deepdiff 8.6.2 like the app (it
  had bw2data 4.7, which brought deepdiff 7.0.1; see `notes/2026-11-22-bw2data-4.8-fuer-stephan.md`), and an
  environment set up earlier is brought up to date at the next scenario job. The pins resolve on Windows, Linux and
  macOS (uv, Python 3.12). Open: one real premise run with ecoinvent (Stephan), in a test copy of a project.
- A large release (several products, factors by location, single scores, open data, climate over time, HESTIA):
  Stephan's manual test with real data, see "Manual tests" in [ci.md](ci.md). Under way on the installed candidate
  (23b45cc, then cfdf7ad); found and fixed so far: the uncertainty analysis on BAFU 2026 and the names in "What drives
  the spread?" (#16). Still open: HESTIA's prepared file imported into a test copy of a project with BAFU 2026 and
  into one with ecoinvent 3.13 cut-off (the link table), a product calculated, "Other database" and "Move to this
  background" tried once; the other points of "Manual tests". #18 changes the HESTIA dialog and import after the
  candidate: the HESTIA points are tested on `main` with #18 (or on a second candidate).
- HESTIA's prepared file: the release `hestia-2026-04-30` of `stephan-pfister/lca-wrench-site-data` is published
  (2026-12-14) with the file (3,180,082 bytes, the checksum in `hestia.DOWNLOAD`) and its README; "Download" in the
  dialog imported it on a copy of a BAFU 2026 project (684 datasets). For #18 the second file
  `hestia-2026-04-30-original.json.gz` (3,195,302 bytes) and its README were added to the same release (2026-12-16);
  the size and SHA-256 GitHub reports match `hestia.PUBLISHED` on `main`.
- Pre-release `v0.2.0-rc1` (decided on 2026-12-14): the tag on cfdf7ad and a GitHub pre-release (not marked Latest),
  with the unsigned packages built from it (`pack_mac.sh`, `pack_linux.sh`, `pack_windows.sh`) and their SHA-256 in
  the notes. Published on 2026-12-14 after the workflow on cfdf7ad was green:
  https://github.com/lca-wrench/lca-wrench/releases/tag/v0.2.0-rc1 (annotated tag, 0.1.0 stays Latest). The sizes and
  SHA-256 GitHub reports for the three files match the packages and the notes (Mac 4596dffc…, Windows bcababf5…,
  Linux 0f8a7083…); each package's `VERSION` is `0.2.0 cfdf7ad 2026-12-14`. Stephan's LCA Wrench is installed from
  its Mac package.
- Then for 0.2.0: the release commit with the date, the tag `v0.2.0` on it, and the packages built from it, the Mac
  app signed and notarized. This Mac has no "Developer ID Application" certificate (checked on 2026-12-14): the
  signed package is built where the certificate is.
