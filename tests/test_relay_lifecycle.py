"""Connection life cycle of the relay over real sockets.

The orderings covered here are the counterexamples found by the TLA+ model in
formal/relay/RelayLifecycle.tla.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest

from relay import server as relay_server
from relay.protocol import PROTOCOL_VERSION, InstanceStatus, read_frame, write_frame
from relay.server import RelayServer

INSTANCE = "/lifecycle-test/ProjectA"
Conn = tuple[asyncio.StreamReader, asyncio.StreamWriter]


@pytest.fixture
async def relay() -> AsyncIterator[RelayServer]:
    server = RelayServer(port=0)
    task = asyncio.create_task(server.start())
    await _until(lambda: server._server is not None)
    yield server
    await server.stop()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def _until(condition: Any, timeout: float = 3.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.005)


async def _connect(relay: RelayServer, instance_id: str = INSTANCE) -> Conn:
    assert relay._server is not None
    reader, writer = await asyncio.open_connection("127.0.0.1", relay._server.sockets[0].getsockname()[1])
    await write_frame(
        writer,
        {"type": "REGISTER", "protocol_version": PROTOCOL_VERSION, "instance_id": instance_id, "project_name": "A"},
    )
    assert (await read_frame(reader))["success"] is True
    return reader, writer


async def test_takeover_keeps_the_new_connection(relay: RelayServer) -> None:
    old_reader, _old_writer = await _connect(relay)
    new_reader, new_writer = await _connect(relay)

    assert await old_reader.read() == b""
    await write_frame(new_writer, {"type": "STATUS", "status": "busy", "detail": "compiling"})

    await _until(lambda: (i := relay.registry.get(INSTANCE)) is not None and i.status == InstanceStatus.BUSY)
    assert not new_reader.at_eof()
    assert not relay._heartbeat_tasks[INSTANCE].done()


async def test_unresponsive_unity_is_disconnected(relay: RelayServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(relay_server, "HEARTBEAT_INTERVAL_MS", 10)
    monkeypatch.setattr(relay_server, "HEARTBEAT_TIMEOUT_MS", 20)
    _unity = await _connect(relay)  # kept open, never answers PING

    await _until(lambda: relay.registry.get(INSTANCE) is None)


async def test_unity_that_stops_reading_is_disconnected(relay: RelayServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(relay_server, "HEARTBEAT_INTERVAL_MS", 10)
    monkeypatch.setattr(relay_server, "HEARTBEAT_TIMEOUT_MS", 20)
    _unity = await _connect(relay)
    instance = relay.registry.get(INSTANCE)
    assert instance is not None and instance.writer is not None
    instance.writer.write(b"x" * 50_000_000)  # more than the socket buffers hold: drain() now blocks

    await _until(lambda: relay.registry.get(INSTANCE) is None)


async def test_explicit_default_survives_reconnect_of_previous_default(relay: RelayServer) -> None:
    other = "/lifecycle-test/ProjectB"
    _, writer = await _connect(relay)
    _other = await _connect(relay, other)
    await write_frame(writer, {"type": "STATUS", "status": "reloading"})
    writer.close()
    await _until(lambda: relay.registry.get(INSTANCE) is None)

    assert relay.registry.set_default(other)
    _reconnected = await _connect(relay)

    default = relay.registry.get_default()
    assert default is not None and default.instance_id == other


async def test_failed_registration_reply_leaves_nothing_registered(
    relay: RelayServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    replied = asyncio.Event()

    async def fail(*_: object) -> None:
        replied.set()
        raise ConnectionResetError

    monkeypatch.setattr(relay_server, "write_frame", fail)
    with pytest.raises(asyncio.IncompleteReadError):
        await _connect(relay)

    assert replied.is_set()
    await _until(lambda: relay.registry.get(INSTANCE) is None)
