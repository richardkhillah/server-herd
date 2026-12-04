import aiohttp
import asyncio
import collections
import json
import logging
import sys
import os
import time
from dataclasses import dataclass

from protocol import ClientLocation, IAmAt, ProtocolError, WhatsAt, format_invalid, format_location, parse_message
from topology import PORTS, NEIGHBORS

from pathlib import Path
env_path = Path(__file__).resolve().parent / ".env"
if env_path.exists():
    from dotenv import load_dotenv
    load_dotenv(env_path)

use_dummy_api = True
use_my_herd = True

def init_logger(name: str) -> None:
    logger = logging.getLogger(f"server.{name}")
    logger.setLevel(logging.DEBUG)

    
    c_handler = logging.StreamHandler()
    f_handler = logging.FileHandler(name+".log", mode="w")
    c_handler.setLevel(logging.DEBUG)
    f_handler.setLevel(logging.INFO)

    c_format = logging.Formatter('%(levelname)s:%(name)s:%(message)s')
    f_format = logging.Formatter('%(levelname)s:%(name)s:%(message)s')
    c_handler.setFormatter(c_format)
    f_handler.setFormatter(f_format)

    logger.addHandler(c_handler)
    logger.addHandler(f_handler)


MYNAME=""

IPADDR='127.0.0.1'

USAGE = (
    f"Usage {sys.argv[0]} [srvname]"
)
NEIGHBOR_CLOSE_TIMEOUT = 2


@dataclass
class ServerStats:
    messages: int = 0
    invalid: int = 0
    floods_sent: int = 0
    flood_failures: int = 0
    last_activity: float | None = None


class Server:
    def __init__(self, name: str, host: str, port: int, neighbors: set[tuple[str, int]]):
        self.name: str = name
        self._host: str = host
        self.port: int = port
        self.neighbors: set[tuple[str, int]] = neighbors
        self.locations: dict[str, ClientLocation] = {}
        self._server: asyncio.Server | None = None
        self.stats: ServerStats = ServerStats()

        self._logger = logging.getLogger(f"server.{self.name}")

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle_connection, self._host, port=self.port)
        self.port = self._server.sockets[0].getsockname()[1]
        self._logger.info(f'Started {self.name} on port {self.port}')

    async def serve_forever(self) -> None:
        assert self._server is not None # start() must run first
        async with self._server:
            await self._server.serve_forever()

    async def stop(self) -> None:
        assert self._server is not None # start() must run first
        self._server.close()
        self._server.abort_clients()
        await self._server.wait_closed()

    def is_serving(self) -> bool:
        return self._server is not None and self._server.is_serving()

    async def _update_location(self, location: ClientLocation) -> None:
        stored_location = self.locations.get(location.client)
        if stored_location is not None and not location.is_newer_than(stored_location):
            return None

        self.locations[location.client] = location
        await self._flood_to_neighbors(location)

    async def _flood_to_neighbors(self, location: ClientLocation) -> None:
        at = format_location(location) + "\n"
        for name, port in self.neighbors:
            try:
                reader, writer = await asyncio.open_connection(self._host, port)
            except OSError:
                self.stats.flood_failures += 1
                self._logger.info(f"Unable to connect to {name}")
                continue
            
            try:
                writer.write(at.encode())
                await writer.drain()
                writer.write_eof()
                self.stats.floods_sent += 1
                await asyncio.wait_for(reader.read(), timeout=NEIGHBOR_CLOSE_TIMEOUT)
            except TimeoutError:
                self._logger.warning(f"{self.name} gave up waiting on peer {name}")
            finally:
                writer.close()
                await writer.wait_closed()

    async def _handle_message(self, text: str, received_at: float) -> str | None:
        self.stats.last_activity = time.monotonic()
        self.stats.messages += 1

        try:
            message = parse_message(text)
        except ProtocolError:
            self.stats.invalid += 1
            return format_invalid(text)
        
        match message:
            case IAmAt(client, coordinates, timestamp):
                skew = received_at - float(timestamp)
                new_location = ClientLocation(
                    server=self.name,
                    skew=skew,
                    client=client,
                    coordinates=coordinates,
                    timestamp=timestamp
                )
                
                stored_location = self.locations.get(new_location.client)
                if stored_location is None or new_location.is_newer_than(stored_location):
                    await self._update_location(new_location)
                
                reply = format_location(new_location)
                return reply
            case WhatsAt(client, radius_km, limit):
                client_location = self.locations.get(client)
                if client_location is None:
                    self.stats.invalid += 1
                    return format_invalid(text)
                
                at = format_location(client_location)
                api_response = await api_call(client_location.coordinates, radius_km, limit)
                reply = at + '\n' + json.dumps(api_response)
                return reply
            case ClientLocation():
                await self._update_location(message)
                return None

    async def _handle_connection(self, 
                                 reader: asyncio.StreamReader, 
                                 writer: asyncio.StreamWriter
    ) -> None:
        try:
            async for line in reader:
                received_at = time.time()
                text = line.decode()
                self._logger.info(f"[{self.name}] received: {text.strip()}")
                reply = await self._handle_message(text, received_at)
                if isinstance(reply, str):
                    writer.write((reply + '\n').encode())
                    await writer.drain()
                    self._logger.info(f"[{self.name}] sent: {reply.strip()}")
        except ValueError:
            host = writer.get_extra_info('peername')[0]
            self._logger.warning(f"[{self.name}] received: from {host}, input exceeds 65536 bytes, command dropped")
        finally:
            writer.close()
            await writer.wait_closed()


async def dummy_api_call(location, radius, pagination):
    import aiofiles
    async with aiofiles.open('places_raw.json', mode='r') as rf:
        read_data = await rf.read()
    data = json.loads(read_data)
    data['results'] = data['results'][:pagination]
    return data

async def places_api_call(location, radius, pag):
    key = os.getenv("PLACES_API_KEY", "need-to-get-google-places-api-key") # returns None if variable is missing
    url=(
        f'https://maps.googleapis.com/maps/api/place/nearbysearch/json' +
        f'?location={location}' +
        f'&radius={radius}' +
        f'&key={key}'
    )
    ret = None
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as resp:
            data = await resp.text()
            json_data = json.loads(data)
            json_data['results'] = json_data['results'][:pag]
            return json_data

api_call = places_api_call
if use_dummy_api:
    api_call = dummy_api_call

def parse(args):
    arguments = collections.deque(args)
    name=None
    while arguments:
        current = arguments.popleft()
        if name is None:
            if current in ["-h", "--help"]:
                print(USAGE)
                sys.exit(0)
            else:
                name = current
        else:
            print(USAGE)
            sys.exit(0)
    try:
        port = PORTS[name]
        neighbor_names = NEIGHBORS[name]
    except KeyError:
        raise Exception(f"\"{name}\" not a valid server.")
    return name, port, neighbor_names

async def main():
    sname, port, neighbor_names = parse(sys.argv[1:])
    if not sname:
        raise SystemExit(USAGE)
    
    init_logger(sname)

    neighbors = set(zip(neighbor_names, [PORTS[n] for n in neighbor_names]))
    server = Server(sname, IPADDR, port, neighbors)
    
    await server.start()
    await server.serve_forever()

if __name__=='__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info(f"Keyboard Interrupt. Shutting down.\n")
        sys.exit(0)