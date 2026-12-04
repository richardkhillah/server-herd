import asyncio
import unittest
import time

from server import Server, ServerStats

CLIENT="kiwi.cs.ucla.edu"
COORDS = "+34.068930-118.445127"
TIMESTAMP = "1621464827.959498503"

async def send(port: int, line: str) -> str:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write((line + '\n').encode())
    await writer.drain()
    writer.write_eof()
    reply = await asyncio.wait_for(reader.read(), timeout=5)
    writer.close()
    await writer.wait_closed()
    return reply.decode()

async def _cleanup(writer: asyncio.StreamWriter):
        writer.close()
        await writer.wait_closed()

class SingleServerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = Server("Bailey", "127.0.0.1", 0, set()) #no neighbors
        await self.server.start()
        self.addAsyncCleanup(self.server.stop)

    def stored_coordinate(self, client: str):
        return str(self.server.locations[client].coordinates)

    async def test_is_serving_follows_start_and_stop(self):
        self.assertTrue(self.server.is_serving())
        await self.server.stop()
        self.assertFalse(self.server.is_serving())

    async def test_iamat_gets_at_reply(self):
        reply = await send(self.server.port, f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}")
        self.assertTrue(reply.startswith("AT Bailey "))
        self.assertIn(f"{CLIENT} {COORDS} {TIMESTAMP}", reply)
        self.assertEqual(self.stored_coordinate(CLIENT), COORDS)

    async def test_whatsat_unknown_client_gets_question_mark(self):
        reply = await send(self.server.port, f"WHATSAT {CLIENT} 10 5")
        self.assertTrue(reply.startswith("? "))

    async def test_newer_iamat_replaces_location(self):
        await send(self.server.port, f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}") 
        await send(self.server.port, f"IAMAT {CLIENT} +10.000000-20.000000 1621464900.0")
        self.assertEqual(self.stored_coordinate(CLIENT), "+10.000000-20.000000")
    
    async def test_unknown_command_gets_question_mark(self):
        reply = await send(self.server.port, "ATTACK ") # ATTACK.startswith("AT")
        self.assertTrue(reply.startswith("? "))
    
    async def test_bare_at_gets_question_mark(self):
        reply = await send(self.server.port, "AT")
        self.assertTrue(reply.startswith("? "))
    
    async def test_unsigned_coordinates_get_question_mark(self):
        reply = await send(self.server.port, f"IAMAT {CLIENT} 34.068930-118.445127 {TIMESTAMP}")
        self.assertTrue(reply.startswith("? "))

    async def test_stale_iamat_coordinates_are_not_stored(self):
        await send(self.server.port, f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}")
        reply_for_stale_iamat = await send(self.server.port, f"IAMAT {CLIENT} +35.068930-120.445127 1621464600.959498503")
        fields = reply_for_stale_iamat.split()
        self.assertEqual(fields[3:], [CLIENT, "+35.068930-120.445127", "1621464600.959498503"])
        self.assertEqual(self.stored_coordinate(CLIENT), COORDS)

    async def test_origin_server_name_is_stored_in_server_locations(self):
        _ = await send(self.server.port, f"AT Clark +0.263873386 {CLIENT} {COORDS} {TIMESTAMP}")
        self.assertEqual(self.server.locations[CLIENT].server, "Clark")

    async def test_two_commands_on_one_connection_each_reply_read_before_next_command_is_sent(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.server.port)
        self.addAsyncCleanup(_cleanup, writer)
        
        writer.write((f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}\n").encode())
        await writer.drain()
        reply = await asyncio.wait_for(reader.readline(), timeout=5)
        self.assertTrue(reply.startswith(b"AT Bailey"))
        self.assertTrue(reply.decode().strip().endswith(f"{CLIENT} {COORDS} {TIMESTAMP}"))

        writer.write(("bad command\n").encode())
        await writer.drain()
        reply = await asyncio.wait_for(reader.readline(), timeout=5)
        self.assertEqual(reply.decode().strip(), '? bad command')

    async def test_two_commands_send_in_one_write_each_get_its_own_reply(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.server.port)
        self.addAsyncCleanup(_cleanup, writer)
        
        writer.write((f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}\nbad command\n").encode())
        await writer.drain()

        reply = await asyncio.wait_for(reader.readline(), timeout=5)
        self.assertTrue(reply.decode().startswith("AT Bailey"))

        reply = await asyncio.wait_for(reader.readline(), timeout=5)
        self.assertEqual(reply.decode().strip(), '? bad command')

    async def test_line_and_its_reply_both_show_in_log(self):    
        with self.assertLogs("server", level='INFO') as output:
            await send(self.server.port, "bad line")
        self.assertIn("INFO:server.Bailey:[Bailey] received: bad line", output.output)
        self.assertIn("INFO:server.Bailey:[Bailey] sent: ? bad line", output.output)

    async def test_long_line_gets_no_reply(self):
        with self.assertLogs('server', level='WARNING') as log:
            reply = await send(self.server.port, 'a'*70000)
        self.assertIn(f'WARNING:server.Bailey:[Bailey] received: from 127.0.0.1, input exceeds 65536 bytes, command dropped', log.output)
        self.assertEqual(reply, '')

    async def test_stuck_neighbor_delays_reply_only_by_the_timeout(self):
        release = asyncio.Event()

        async def stuck_handler(reader, writer):
            await release.wait()    # hold the cxn open
            writer.close()
            await writer.wait_closed()

        stuck_neighbor = await asyncio.start_server(stuck_handler, "127.0.0.1", 0)
        port = stuck_neighbor.sockets[0].getsockname()[1]

        async def shut_stub():
            release.set()
            stuck_neighbor.close()
            await stuck_neighbor.wait_closed()

        self.addAsyncCleanup(shut_stub)

        self.server.neighbors = {("Stuck", port)}

        with self.assertLogs("server", level="WARNING") as log:
            start = time.monotonic()
            reply = await send(self.server.port, f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}") # waits up to 5 seconds for a response
            stop = time.monotonic()
        elapsed = stop - start
        self.assertTrue(reply.startswith("AT Bailey"))
        expected_words =["Bailey", "Stuck"]
        for entry in log.output:
            self.assertTrue(
                all(word in entry for word in expected_words),
                f"expected one of {expected_words} in log output, got: \n{log.output}"
            )
        self.assertGreaterEqual(elapsed, 1.9)

    async def test_down_neighbor_does_not_stop_the_reply(self):
        down_neighbor = await asyncio.start_server(lambda reader, writer: None, "127.0.0.1", 0)
        port = down_neighbor.sockets[0].getsockname()[1]
        down_neighbor.close()
        await down_neighbor.wait_closed()   # nothing listens on this port any more

        self.server.neighbors = {("Down", port)}

        with self.assertLogs("server", level="INFO") as log:
            reply = await send(self.server.port, f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}")
        self.assertTrue(reply.startswith("AT Bailey"), f"got: {reply!r}")
        self.assertTrue(
            any("Down" in entry for entry in log.output),
            f"expected a log entry naming Down, got:\n{log.output}"
        )

    async def test_stop_returns_with_an_idle_client_connected(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.server.port)
        self.addAsyncCleanup(_cleanup, writer)
        writer.write(b"deadbeef\n")
        await writer.drain()
        await asyncio.wait_for(reader.readline(), timeout=5)

        await asyncio.wait_for(self.server.stop(), timeout=1)

        self.assertFalse(self.server.is_serving())

    async def test_new_server_has_clean_stats(self):
        self.assertEqual(self.server.stats, ServerStats())

    async def test_active_server_has_last_activity(self):
        before = time.monotonic()
        await send(self.server.port, f"AT Clark +0.263873386 {CLIENT} {COORDS} {TIMESTAMP}")
        after = time.monotonic()
        self.assertGreaterEqual(self.server.stats.last_activity, before)
        self.assertLessEqual(self.server.stats.last_activity, after)

    async def test_valid_line_increments_stats_messages_only(self):
        await send(self.server.port, f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}")
        self.assertEqual(self.server.stats.messages, 1)
        self.assertEqual(self.server.stats.invalid, 0)

    async def test_invalid_line_increments_stats_invalid(self):
        await send(self.server.port, "Invalid")
        self.assertEqual(self.server.stats.messages, 1)
        self.assertEqual(self.server.stats.invalid, 1)

    async def test_whatsat_for_unknown_client_increments_invalid(self):
        await send(self.server.port, f"WHATSAT {CLIENT} 10 5")
        self.assertEqual(self.server.stats.messages, 1)
        self.assertEqual(self.server.stats.invalid, 1)

    async def test_flood_to_up_neighbor_increments_floods_sent_only(self):
        up = Server("Up", "127.0.0.1", 0, set()) #no neighbors
        await up.start()
        self.addAsyncCleanup(up.stop)

        self.server.neighbors = {("Up", up.port)}
        await send(self.server.port, f"AT Clark +0.263873386 {CLIENT} {COORDS} {TIMESTAMP}")

        stats = self.server.stats
        self.assertEqual(stats.messages, 1)
        self.assertEqual(stats.floods_sent, 1)
        self.assertEqual(stats.flood_failures, 0)

        up_stats = up.stats
        self.assertEqual(up_stats.messages, 1)
        self.assertEqual(up_stats.floods_sent, 0)
        self.assertEqual(up_stats.flood_failures, 0)

    async def test_flood_to_down_neighbor_increments_flood_failures_only(self):
        down = await asyncio.start_server(lambda r, w: None, '127.0.0.1', 0)
        port = down.sockets[0].getsockname()[1]
        self.server.neighbors = {("Down", port)}
        down.close()
        await down.wait_closed()

        await send(self.server.port, f"AT Clark +0.263873386 {CLIENT} {COORDS} {TIMESTAMP}")
        stats = self.server.stats
        self.assertEqual(stats.messages, 1)
        self.assertEqual(stats.floods_sent, 0)
        self.assertEqual(stats.flood_failures, 1)

    async def test_server_record_comes_from_its_own_logger(self):
        with self.assertLogs("server.Bailey", "INFO") as output:
            await send(self.server.port, f"IAMAT {CLIENT} {COORDS} {TIMESTAMP}")
        self.assertIn(f"INFO:server.Bailey:[Bailey] received: IAMAT {CLIENT} {COORDS} {TIMESTAMP}", output.output)


if __name__ == "__main__":
    unittest.main()
