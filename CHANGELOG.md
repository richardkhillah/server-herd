# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- `python herd.py` runs all five servers in one process and shows a live status table.
- The status table shows, for each server, the lines it has handled (`MSGS`), how many got a `?` reply (`INVALID`), the floods it sent (`FLOODS`) and the neighbors that refused one (`FAILED`), with totals in the footer, and how long ago it last handled a line (`LAST SEEN`). The table is 91 characters wide.
- `--refresh` sets the seconds between redraws (default 1.0, minimum 0.1).
- Automated tests for the server, the herd and the console.
- `requirements.txt` with pinned dependencies.

### Changed

- The server parses and formats every message with `protocol.py`. Forwarded locations keep the name of the server that first received them, and flooding stops at the first server that already has the location.

- The places API key is read from `PLACES_API_KEY`, in the environment or `.env`, instead of an `env.py` module.
- The server table and neighbor links moved to `topology.py`.
- One connection can carry many commands: each line is answered as soon as it arrives, so the servers work interactively with `nc`.
- Every line a server receives and every reply it sends is logged, naming the server.
- A server waits for each neighbor to finish flooding (at most 2 seconds per neighbor) before it replies, so a reply means every reachable server has the location.
- Python 3.13 or newer is required.

### Fixed

- A newer `IAMAT` now replaces the stored location.
- Malformed lines (an unknown command, a bare `AT`, unsigned coordinates) get a `? <line>` reply instead of crashing the handler.
- A line longer than 64 KiB is logged and its connection closed, instead of raising an unhandled error.
- A client that stays connected no longer keeps the herd from exiting on Ctrl-C: stopping a server drops its open client connections.
- A rare warning after the tests (`'NoneType' object is not iterable`), caused by flood connections still open when the herd stopped.

### Removed

- `request.py`, `record.py` and `projectExceptions.py`, replaced by `protocol.py`.

- The `seas_herd` port table.
- `Makefile`, which built the class submission.
