import asyncio
import unittest

from server import Server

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

class SingleServerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = Server("Bailey", "127.0.0.1", 0, set()) #no neighbors
        await self.server.start()

    async def asyncTearDown(self):
        await self.server.stop()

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

if __name__ == "__main__":
    unittest.main()
