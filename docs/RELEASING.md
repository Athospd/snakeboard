# Releasing snakeboard

Releases publish to PyPI from a GitHub tag, through trusted
publishing — no API token is stored anywhere. This page is the
maintainer's checklist; everything except the one-time PyPI/GitHub
settings below is already in the repo (`.github/workflows/release.yml`).

## Version policy

- The version lives in `pyproject.toml` (`project.version`) and is
  mirrored by the git tag (`v0.1.0`, `v0.2.0`, …).
- snakeboard supports the Snakemake 9.x series it is built against
  (`snakemake>=9.27.2,<10` in `pyproject.toml`). A snakeboard minor
  release is the unit in which Snakemake compatibility is rechecked:
  bump the pin (and re-record `tests/fixtures/` if the printed
  formats moved) when support for a new Snakemake series is taken on,
  never silently.
- `CHANGELOG.md` carries the release notes: rename `## Unreleased`
  (or start one) and date the section on release day.

## One-time setup (maintainer, in a browser)

Trusted publishing has to be configured on both sides once:

1. **PyPI**: with the PyPI account that will own the project, use
   <https://pypi.org/manage/account/publishing/> → "Add a new pending
   publisher": owner `Athospd`, repository `snakeboard`, workflow
   `release.yml`, environment `pypi`. (A pending publisher can be
   registered before the first release exists; the first successful
   publish then creates the project under that account.)
2. **GitHub**: in the repository settings, create an environment
   named `pypi` (no protection rules needed; the workflow references
   it so PyPI can match the claim). Nothing secret goes anywhere:
   the workflow's OIDC token is minted per run.

## Cutting a release

1. Bump `project.version` in `pyproject.toml`; finalize the
   `CHANGELOG.md` section (heading `## [X.Y.Z] - YYYY-MM-DD`).
2. Run the checks locally: `python -m unittest discover -s tests`
   and `python tests/browser_check.py`.
3. Commit, push `main`, wait for CI green.
4. Tag and push: `git tag vX.Y.Z && git push origin vX.Y.Z`.
5. The Release workflow tests, builds sdist + wheel, and publishes.
   Verify on <https://pypi.org/project/snakeboard/> and with a clean
   `pip install snakeboard` in a throwaway venv.

## Local fallback (only if Actions publishing breaks)

Build locally (`python -m build`) and upload with `twine` using a
PyPI API token created for the project. Prefer fixing the workflow
over normalizing this path — credentials in CI logs are how projects
get taken over.
