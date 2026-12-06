import argparse
import asyncio
import collections
import logging
import sys
import time
from dataclasses import dataclass

from console import run_console
from server import Server, IPADDR
from topology import NEIGHBORS, PORTS

_MINIMUM_REFRESH = 0.1


@dataclass(frozen=True)
class ServerStatus:
    name: str
    port: int
    serving: bool
    started_at: float | None
    clients: frozenset[str]
    messages: int
    invalid: int
    floods_sent: int
    flood_failures: int
    last_activity: float | None


class _RecentLines(logging.Handler):
    def __init__(self, max_lines=200, level=logging.INFO):
        super().__init__(level)
        self._lines: collections.deque[str] = collections.deque(
            maxlen=max_lines)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._lines.append(self.format(record))
        except Exception:
            self.handleError(record)

    def get_lines(self, n: int = 200) -> list[str]:
        return list(self._lines)[-n:] if n > 0 else []


class Herd:
    def __init__(self, ports: dict[str, int], neighbors: dict[str, list[str]]):
        self._neighbors: dict[str, list[str]] = neighbors
        self._servers: dict[str, Server] = {
            name: Server(name, IPADDR, port, set()) # no neighbors for now
            for name, port in ports.items()
        }
        self._started_at: dict[str, float] = {}
        self._recent: dict[str, _RecentLines] = {}
        for name, server in self._servers.items():
            handler = _RecentLines()
            self._recent[name] = handler
            server.logger.addHandler(handler)
            server.logger.setLevel(logging.INFO)

    async def start(self) -> None:
        # Start all servers and record their start times
        for name, server in self._servers.items():
            await server.start()
            self._started_at[name] = time.monotonic()
        # wire the neighbors
        for name, server in self._servers.items():
            server.neighbors = {(n, self._servers[n].port) for n in self._neighbors[name]}

    async def stop(self) -> None:
        for server in self._servers.values():
            await server.stop()

    def snapshot(self) -> tuple[ServerStatus, ...]:
        snap = []
        for name, server in self._servers.items():
            serving=server.is_serving()
            stats = server.stats
            snap.append(ServerStatus(
                name=name,
                port=server.port,
                serving=serving,
                started_at=self._started_at[name] if serving else None,
                clients=frozenset(server.locations),
                messages=stats.messages,
                invalid=stats.invalid,
                floods_sent=stats.floods_sent,
                flood_failures=stats.flood_failures,
                last_activity=stats.last_activity,
            ))
        return tuple(snap)

    def recent_lines(self, name: str, n: int = 200) -> list[str]:
        return self._recent[name].get_lines(n)


def _refresh_type(arg):
    if (a := float(arg)) >= _MINIMUM_REFRESH:
        return a
    raise argparse.ArgumentTypeError(f"must be at least {_MINIMUM_REFRESH}")


def parse_args(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('--refresh', 
                        default=1.0, 
                        help=f'Seconds between redraws, minimum {_MINIMUM_REFRESH}; (Default: 1.0)',
                        type=_refresh_type
    )
    return parser.parse_args(argv)


async def main():
    args = parse_args(sys.argv[1:])
    logging.basicConfig(level=logging.INFO, filename='herd.log')
    herd = Herd(PORTS, NEIGHBORS)
    await herd.start()
    try:
        await run_console(herd, args.refresh)
    finally:
        await herd.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
