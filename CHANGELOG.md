# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.7] - 2026-12-20

### Added

- `User.name`, the single name field the current API returns.
  `User.display_name` falls back to it when the API sends no display name.
- `ApiError` for every error status not covered by a more specific exception.
  Its message is built from the API's `errors` list and `error_code`.
- `py.typed`, so type checkers use the library's annotations.
- A test suite that runs against a local fake API server.
- Project metadata on PyPI: license, author, classifiers and links.

### Changed

- Documented the visibility values from the 2026-10-06 API update
  (`followers_only`, `mutual_followers_only`) and the `category:subcategory`
  activity type format.
- A response that isn't a JSON object now raises `ApiError` instead of failing
  later with a `TypeError`.
- `User.email` no longer raises `KeyError` when the API leaves it out.
- The README now describes the library rather than the Home Assistant
  integration.

## [0.1.6] and earlier

Published to PyPI before this changelog existed.

[0.1.7]: https://github.com/scriptsandthings/aioridewithgps/releases/tag/v0.1.7
[0.1.6]: https://pypi.org/project/aioridewithgps/0.1.6/
