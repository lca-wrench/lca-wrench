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

## Open for 0.2.0 (as of 2026-12-07)

0.1.1 was prepared but never released: 0.2.0 is the next release after 0.1.0, and its changelog covers everything
since then, the fixes of 0.1.1 included. Version, changelog, `CITATION.cff` and README are set for 0.2.0.

- `CITATION.cff` says `date-released: "2026-12-07"`, the day the release was prepared: set it to the actual day.
- The GitHub workflow on the release commit: the pull request #6 carries all of 0.2.0 (it contains #3), and the
  section "Unreleased" of the changelog is folded into 0.2.0. The WebKit timing problem on macOS is fixed (macOS passed
  on #3 with 8fb575e); the last macOS run of #6 was cancelled and has to run again.
- `docs/validation.md`: the runs of the 0.2.0 candidates on Windows (4a471b7) and macOS (64b47f5) are in, all cases
  within the bounds. Rerun on the release commit if it changes the calculation after them (Linux too, if wanted).
  The macOS report of 0.1.1 never came in; its row is gone, as 0.1.1 was not released.
- `lca_wrench/premise-requirements.txt` still pins bw2data 4.7 (the app uses 4.8), with deepdiff 7.0.1 in the
  separate premise environment; see `notes/2026-11-22-bw2data-4.8-fuer-stephan.md`. A decision for Stephan and Kilian:
  switch to 4.8 and try one real premise run (needs ecoinvent), or keep 4.7 and say so in the release notes.
- A large release (several products, factors by location, single scores, open data): Stephan's manual test with real
  data, see "Manual tests" in [ci.md](ci.md).
- Packages from the release commit, the Mac app signed and notarized.
