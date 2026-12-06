# Decision log

Why the project is built the way it is. Bounds, acceptance checks and scope live in the Jira tickets (`HERD-n`) named here.

## Agreed

| # | Decision |
|---|---|
| D1 | **Standalone portfolio project** (2026-11-13). Inspired by the UCLA CS131 proxy-herd assignment, but no longer coursework. |
| D2 | **Readability first** (2026-11-13). Clear names and logical flow are the primary goal, because the code will be shown publicly. |
| D3 | **Geoapify, not Google Places** (2026-11-13). Google now requires payment info. |
| D4 | **One port table** (2026-11-13). The `seas_herd` table goes away; a single table serves the whole project. |
| D5 | **`topology.py` is the only home for ports and neighbors** (2026-11-15). `server.py` and `herd.py` both import it, so they never import each other. |
| D6 | **Messages are newline-terminated lines** (2026-11-15). A connection can carry several, so the servers work interactively with `nc`. |
| D7 | **Servers flood the same `AT` line the client gets** (2026-11-15). No visited list. This leaves one message format, and the original server's name survives every hop. |
| D8 | **Flooding stops by timestamp** (2026-11-15). A server stores and forwards a location only when its timestamp is newer than the stored one, so a duplicate stops at the first server that has it. |
| D9 | **A stale `IAMAT` is answered, not stored** (2026-11-15). The reply is the `AT` line built from the message just received. It isn't stored or flooded, and it's logged. |
| D10 | **`WHATSAT` radius and limit start at 1, not 0** (2026-11-15). Geoapify rejects 0 for both. Bounds: HERD-8. |
| D11 | **Store, flood, then reply** (2026-11-15). Neighbors are sent to one at a time, before the client gets its reply. *(Refined by D28.)* |
| D12 | **The herd never tells a server how to behave** (2026-11-15). It sets up, starts, monitors, stops and restarts servers. So no places-lookup function is passed into `Server` or `Herd`. |
| D13 | **Places settings come only from the environment** (2026-11-15). `FAKE_PLACES=1` picks the sample file; the planned `--fake-places` flags are dropped. Values: HERD-12, HERD-13. |
| D14 | **Bad settings stop startup** (2026-11-15). Both entry points call `places.check_settings()`, which exits with a clear message. |
| D15 | **A Geoapify failure replies `? <line>`** (2026-11-15). A client error, a non-200 status or a timeout all get the exact line received back, and the reason is logged. |
| D16 | **`sample_places.json` sits next to `places.py`** (2026-11-15). The app reads it under `FAKE_PLACES=1`, not only the tests. Fine for now. |
| D17 | **All servers run in the herd's process** (2026-11-15). One asyncio event loop. Separate processes may come later. |
| D18 | **A leading underscore means nothing outside uses it** (2026-11-15). Applies to classes and modules. `Herd`'s attributes are private, and `Server` offers `stop()` and `is_serving()` so `_server` stays private. |
| D19 | **`Herd.snapshot()` returns frozen copies** (2026-11-15). The table is drawn from `ServerStatus` rows, not from the herd, so drawing can't change anything. |
| D20 | **The console calls only `Herd`'s public methods** (2026-11-15). Plain method calls, no broker. It knows nothing about servers. |
| D21 | **`Herd.stop_server()` and `start_server()` return nothing** (2026-11-15). Command–query separation; repeating one is a no-op. The console writes all the wording. |
| D22 | **Commands return `ShowLine`, `ShowPage` or `Quit`** (2026-11-15). Renamed because "message" means only a protocol line. |
| D23 | **Long output opens in `less`, short results use one line** (2026-11-15). Works like `git log`: `q` returns to the table. Confirmations and errors never open the pager. |
| D24 | **The console reads stdin with `loop.add_reader`** (2026-11-15). No `asyncio.Protocol` class. |
| D25 | **Plain ANSI escape codes** (2026-11-15). No new Python dependency for the display. |
| D26 | **Every line in and every reply out is logged, at the connection** (2026-11-29). `_handle_connection` logs each line it receives and each reply it sends, at INFO, naming the server. One place covers every branch, so none can forget, and a herd log shows which server said what. A forwarded `AT` has no reply, so only its line is logged. Replaces the single `logger.info(reply)` in the `IAMAT` case. Work: HERD-10. |
| D27 | **Ctrl-C drops client connections; the console's `stop` shuts down gracefully** (2026-11-30). Ctrl-C is a kill: each server aborts its open client connections (`asyncio.Server.abort_clients()`) before waiting for its handlers, so an idle `nc` can't hang shutdown. The console's `stop` command allows for a delay and shuts a server down properly. Both need Python 3.13 or newer. Work: HERD-10 (Ctrl-C), HERD-27 (console `stop`). |
| D28 | **A server waits for each neighbor to finish before replying** (2026-11-30). Refines D11. To flood, a server writes the `AT` line, half-closes (`write_eof`), then waits until the neighbor closes its end, at most 2 s, before moving to the next neighbor. A neighbor closes only after its own flood, so when the client gets its reply, every reachable server has the location, and no flood connection is still in flight (that in-flight connection caused the teardown warning). On timeout the server logs both names and moves on. A neighbor that's down costs nothing (the connect is refused at once); a stuck one costs at most 2 s. Bound: HERD-10. |
| D29 | **One log file per server and one for the herd, appended and rotated** (2026-12-06). Location: all log files live in `.logs/` in the project directory, found next to the code the way `.env` is; the folder is created if missing, and git ignores the whole folder. Files: each server writes `<name>.log` (lowercase, e.g. `bailey.log`), whether it runs alone or in the herd. In herd mode the supervisor writes `herd.log` with only its own lifecycle records (servers starting and stopping). Each line goes to exactly one file. Rotation: appended across runs, never overwritten; rotates at 10 MB and keeps 5 backups (`.1` newest). Format: plain text with UTC ISO 8601 timestamps, e.g. `2026-12-05T20:27:00.123Z [INFO] [server.Bailey] [Bailey] received: …`. Terminal: in herd mode nothing logs to the terminal (neither stdout nor stderr); a server run alone also echoes to the terminal. Setup: handlers are added only at the entry points, by one setup function both `main()`s call; `Server` and `Herd` only get their loggers. The in-memory `_RecentLines` buffer is not a file handler, so it stays in `Herd`. Why: each file tells one component's story, history survives restarts, and tests write no files. Ticket: HERD-33. Compression (HERD-34) and JSON Lines (HERD-35) are deferred to the backlog. *(Closes O4.)* |

## Open

| # | Question |
|---|---|
| O1 | **Console state.** Where does the console keep its state (the paused flag, the reader)? Decide in HERD-25. Proposal: local variables inside `run_console`. |
| O2 | **Minimum terminal size.** What shows when the window is smaller than the table? Decide in HERD-29. Proposal: one line such as "window too small: need 47×10". |
| O3 | **Redraw after resize.** When is the table redrawn? Decide in HERD-29. Proposal: immediately on SIGWINCH, independent of `--refresh`. |
| O5 | **Skip the arrival link when flooding?** (raised 2026-11-28 in HERD-9). Textbook flooding sends a message on every link except the one it arrived on; the herd sends to every neighbor, including the sender, and D8 drops the copy on arrival. Skipping it would cut the forwarded lines per update from 12 to 8 in the current topology, but a server would need the previous hop, which means adding it to the `AT` line (against D7's single format). Until decided: flood to every neighbor. |
| O6 | **Graceful `stop` with an idle client** (raised 2026-11-30 in HERD-10). `Server.wait_closed()` waits for every connection's handler, so a client that stays connected keeps a graceful `stop` waiting forever. Decide in HERD-27. Proposal: `close_clients()` (sends what is already queued, then closes) instead of an open-ended wait. |

Closed: O4 (D29).
