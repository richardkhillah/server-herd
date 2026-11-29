# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- `python herd.py` runs all five servers in one process and shows a live status table.
- `--refresh` sets the seconds between redraws (default 1.0, minimum 0.1).
- Automated tests for the server, the herd and the console.
- `requirements.txt` with pinned dependencies.

### Changed

- The server parses and formats every message with `protocol.py`. Forwarded locations keep the name of the server that first received them, and flooding stops at the first server that already has the location.

- The places API key is read from `PLACES_API_KEY`, in the environment or `.env`, instead of an `env.py` module.
- The server table and neighbor links moved to `topology.py`.

### Fixed

- A newer `IAMAT` now replaces the stored location.
- Malformed lines (an unknown command, a bare `AT`, unsigned coordinates) get a `? <line>` reply instead of crashing the handler.

### Removed

- `request.py`, `record.py` and `projectExceptions.py`, replaced by `protocol.py`.

- The `seas_herd` port table.
- `Makefile`, which built the class submission.
