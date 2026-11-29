import aiohttp
import asyncio
import collections
import json
import logging
import sys
import os
import time

from protocol import ClientLocation, IAmAt, ProtocolError, WhatsAt, format_invalid, format_location, parse_message
from topology import PORTS, NEIGHBORS
from request import Request
from record import Record, Position

from pathlib import Path
env_path = Path(__file__).resolve().parent / ".env"
if env_path.exists():
    from dotenv import load_dotenv
    load_dotenv(env_path)

logger = logging.getLogger(__name__)

use_dummy_api = True
use_my_herd = True

def init_logger(filename):
    logger.setLevel(logging.DEBUG)

    
    c_handler = logging.StreamHandler()
    f_handler = logging.FileHandler(filename+".log", mode="w")
    c_handler.setLevel(logging.DEBUG)
    f_handler.setLevel(logging.INFO)

    c_format = logging.Formatter('%(message)s')
    f_format = logging.Formatter('%(asctime)s - %(message)s')
    c_handler.setFormatter(c_format)
    f_handler.setFormatter(f_format)

    logger.addHandler(c_handler)
    logger.addHandler(f_handler)


MYNAME=""

IPADDR='127.0.0.1'

USAGE = (
    f"Usage {sys.argv[0]} [srvname]"
)

class Server:
    def __init__(self, name: str, host: str, port: int, neighbors: set[tuple[str, int]]):
        self.name: str = name
        self._host: str = host
        self.port: int = port
        self.neighbors: set[tuple[str, int]] = neighbors
        self.locations: dict[str, ClientLocation] = {}
        self._server: asyncio.Server | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self.handle_echo, self._host, port=self.port)
        self.port = self._server.sockets[0].getsockname()[1]
        logger.info(f'Started {self.name} on port {self.port}')

    async def serve_forever(self) -> None:
        assert self._server is not None # start() must run first
        async with self._server:
            await self._server.serve_forever()

    async def stop(self) -> None:
        assert self._server is not None # start() must run first
        self._server.close()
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
                _, writer = await asyncio.open_connection(self._host, port)
                writer.write(at.encode())
                await writer.drain()
                writer.write_eof()
                writer.close()
                await writer.wait_closed()
            except OSError:
                logger.info(f"Unable to connect to {name}")

    async def _handle_message(self, text: str, received_at: float) -> str | None:
        try:
            message = parse_message(text)
        except ProtocolError:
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
                logger.info(reply)
                return reply
            case WhatsAt(client, radius_km, limit):
                client_location = self.locations.get(client)
                if client_location is None:
                    return format_invalid(text)
                
                at = format_location(client_location)
                api_response = await api_call(client_location.coordinates, radius_km, limit)
                reply = at + '\n' + json.dumps(api_response)
                return reply
            case ClientLocation():
                await self._update_location(message)
                return None

    def make_position(self, req):
        return Position(req.lat, req.lon, 
                        radius=req.radius, 
                        pagination=req.pagination, 
                        payload=req._payload)

    def make_record(self, req):
        return Record(
                req.addr,
                req.skew,
                req.client_time,
                self.make_position(req),
            )

    def get_or_create_client_record(self, req):
        try:
            rec = self.locations[req.addr]
        except:
            rec = self.make_record(req)
        return rec

    async def process_request(self, request, rec):
        payload = None

        if request.is_whatsat() and rec.is_new():
            request.mark_invalid()

        if request.is_valid():
            if (request.is_at() or request.is_iamat()) and \
               (rec.is_new() or (rec.client_time < request.client_time)):
                self.locations[rec.addr] = rec
                rec.mark_notnew()
                request.set_flood(True)

            elif request.is_whatsat():
                loc = rec.position.api_location
                rad = request.radius
                pag = request.pagination
                api_response = await api_call(loc, rad, pag)
                payload = json.dumps(api_response)

            else:
                # received duplicate or 
                request.mark_invalid()
        
        return payload

    async def handle_echo(self, 
                          reader: asyncio.StreamReader, 
                          writer: asyncio.StreamWriter
    ):
        data = await reader.read() # Want this to be as many as needed
        received_at = time.time()
        reply = await self._handle_message(data.decode(), received_at)
        if isinstance(reply, str):
            writer.write((reply + '\n').encode())
            await writer.drain()
        writer.close()
        await writer.wait_closed()

    async def respond_to_client(self, writer, request, rec, payload):
        resp = request.response(self.name, rec, payload=payload)
                
        # Reply to sender
        logger.info(f"Send: {resp}")
        writer.write(resp.encode())
        await writer.drain()

        logger.debug("Close the connection")
        writer.close()
        await writer.wait_closed()

    async def propagate(self, request: Request):
        request.mark_visited(self.name)
        visited = request.get_visited()
        to_visit = [n for n in self.neighbors if n[0] not in visited]
        resp = request.flood_response(self.name)
        for neighbor, port in to_visit:
            try:
                _, writer = await asyncio.open_connection(self._host, port)
                logger.info(f'Sent {neighbor}: {resp}')
                writer.write(resp.encode())
                await writer.drain()
                writer.write_eof()
                writer.close()
                await writer.wait_closed()
            except:
                logger.info(f"Unable to connect to {neighbor}")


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
    except:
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