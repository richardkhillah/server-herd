import asyncio
from contextlib import redirect_stderr
import io
import logging
import unittest

from herd import parse_args, Herd
from topology import NEIGHBORS, PORTS
from tests.test_server import send, CLIENT, COORDS, TIMESTAMP


class TopologyTest(unittest.TestCase):
    def test_neighbors_are_symmetric(self):
        for a, neighbors in NEIGHBORS.items():
            for b in neighbors:
                self.assertIn(a, NEIGHBORS[b], f"{a} lists {b}, but {b} doesn't list {a}")


def row_for(snapshot, server_name):
    return {s.name: s for s in snapshot}[server_name]


class HerdTestAsync(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.herd = Herd({name: 0 for name in PORTS}, NEIGHBORS)
        await self.herd.start()

    async def asyncTearDown(self):
        await self.herd.stop()

    async def test_reply_means_jaquez_already_has_the_location(self):
        await send(row_for(self.herd.snapshot(), "Bailey").port,
                    f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}")
        self.assertIn(CLIENT, row_for(self.herd.snapshot(), "Jaquez").clients)

    async def test_snapshot_gives_one_row_per_server(self):
        for snap, name in zip(self.herd.snapshot(), PORTS.keys(), strict=True):
            self.assertEqual(snap.name, name)       # row names match names in PORTS
            self.assertTrue(snap.serving)           # every row running
            self.assertIsNotNone(snap.started_at)   # all started_at
            self.assertNotEqual(snap.port, 0)       # no port 0

    async def test_for_stale_start_time(self):
        await self.herd.stop()
        for snap in self.herd.snapshot():
            self.assertIsNone(snap.started_at)
            self.assertFalse(snap.serving)

    async def test_invalid_command_received_and_does_not_propagate(self):
        await send(row_for(self.herd.snapshot(), "Bailey").port, "? IAMAT server")
        for row in self.herd.snapshot():
            is_bailey = row.name == "Bailey"
            snap_values = [row.messages, row.invalid, row.floods_sent, row.flood_failures]
            expected_values = [1, 1, 0, 0] if is_bailey else [0, 0, 0, 0]
            self.assertEqual(snap_values, expected_values, row.name)
            test = self.assertIsNotNone if is_bailey else self.assertIsNone
            test(row.last_activity)

    async def test_server_recent_lines_contains_received_message(self):
        message = f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}"
        await send(row_for(self.herd.snapshot(), "Bailey").port, message)

        bailey_expected_entry = "[Bailey] received: " + message
        self.assertIn(bailey_expected_entry,
                      self.herd.recent_lines("Bailey", 200))

        servers = PORTS.copy()
        servers.pop("Bailey")
        for name in servers:
            recent_lines = self.herd.recent_lines(name, 200)
            self.assertFalse(any(bailey_expected_entry in line
                                 for line in recent_lines))
            self.assertTrue(any(f"[{name}] received: AT Bailey" in line
                                for line in recent_lines))

    async def test_server_recent_lines_is_empty_for_n_equal_0(self):
        self.assertEqual(self.herd.recent_lines("Bailey", 0), [])

    async def test_server_recent_lines_cap_is_respected(self):
        for i in range(201):
            logging.getLogger("server.Bailey").info(f"line {i}")
        self.assertEqual(len(self.herd.recent_lines("Bailey", 201)), 200)
        self.assertEqual(self.herd.recent_lines("Bailey", 200)[0], "line 1")
        self.assertEqual(self.herd.recent_lines("Bailey", 200)[-1], "line 200")

    async def test_server_recent_lines_last_n_lines(self):
        for i in range(10):
            logging.getLogger("server.Bailey").info(f"line {i}")
        expected_lines = ["line 7", "line 8", "line 9"]
        self.assertEqual(self.herd.recent_lines("Bailey", 3), expected_lines)

    async def test_recent_lines_provides_copy_of_deque(self):
        before = self.herd.recent_lines("Bailey", 200)
        stored_copy = before.copy()
        before.clear()
        after = self.herd.recent_lines("Bailey", 200)
        self.assertEqual(stored_copy, after)


class HerdTest(unittest.TestCase):
    def test_empty_list_defaults_to_1(self):
        self.assertEqual(parse_args([]).refresh, 1.0)

    def test_minimum_refresh_boundary_accepted(self):
        self.assertEqual(parse_args(['--refresh', '0.1']).refresh, 0.1)

    def test_below_minimum_refresh_exits(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parse_args(['--refresh', '0.05'])


if __name__=="__main__":
    unittest.main()
    