"""
Unity Bridge Relay Server

Main server that relays commands between CLI and Unity Editor instances.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.metadata
import logging
import os
import signal
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from .instance_registry import (
    QUEUE_MAX_SIZE,
    AmbiguousInstanceError,
    InstanceRegistry,
    QueuedCommand,
    UnityInstance,
)
from .protocol import (
    PROTOCOL_VERSION,
    CommandMessage,
    ErrorCode,
    ErrorMessage,
    InstancesMessage,
    InstanceStatus,
    MessageType,
    PingMessage,
    RegisteredMessage,
    ResponseMessage,
    read_frame,
    write_frame,
)
from .request_cache import RequestCache
from .status_file import is_any_instance_reloading

logger = logging.getLogger(__name__)

# Valid status detail values (allowlist)
_VALID_DETAILS = frozenset(
    {
        "compiling",
        "running_tests",
        "asset_import",
        "playmode_transition",
        "editor_blocked",
    }
)
_MAX_DETAIL_LEN = 64


def _sanitize_detail(raw: Any) -> str | None:
    """Validate and sanitize status detail from Unity messages."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        return None
    detail = raw.strip()
    if not detail or len(detail) > _MAX_DETAIL_LEN:
        return None
    if detail in _VALID_DETAILS:
        return detail
    logger.warning("Unknown status detail: %s", detail)
    return None


# Default configuration
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 6500
HEARTBEAT_INTERVAL_MS = 5000
HEARTBEAT_TIMEOUT_MS = 15000
HEARTBEAT_MAX_RETRIES = 3  # Disconnect after 3 consecutive failures
RELOAD_TIMEOUT_MS = 30000  # Extended timeout during RELOADING
COMMAND_TIMEOUT_MS = 30000
RELOAD_GRACE_PERIOD_MS = 60000  # Grace period before removing reloading instance

# Logging configuration
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
LOG_BACKUP_COUNT = 5
_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class RelayServer:
    """
    Relay Server for Unity Bridge Protocol.

    Handles connections from:
    - Unity Editor instances (register, status updates, command results)
    - CLI clients (requests, instance queries)
    """

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        reload_grace_period_ms: int = RELOAD_GRACE_PERIOD_MS,
    ) -> None:
        self.host = host
        self.port = port
        self.reload_grace_period_ms = reload_grace_period_ms
        self.registry = InstanceRegistry()
        self.request_cache = RequestCache(ttl_seconds=60.0)
        try:
            self._relay_version = importlib.metadata.version("unity-cli")
        except importlib.metadata.PackageNotFoundError:
            self._relay_version = ""
        self._server: asyncio.Server | None = None
        self._running = False
        self._stop_lock = asyncio.Lock()
        self._stopped = False
        self._pending_commands: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._heartbeat_tasks: dict[str, asyncio.Task] = {}
        # Single Outstanding PING: track pending PONG per instance
        self._pending_pongs: dict[str, asyncio.Event] = {}

    async def start(self) -> None:
        """Start the relay server"""
        await self.request_cache.start()

        self._server = await asyncio.start_server(
            self._handle_connection,
            self.host,
            self.port,
        )
        self._running = True

        addrs = ", ".join(str(sock.getsockname()) for sock in self._server.sockets)
        logger.info(f"Relay Server listening on {addrs}")

        async with self._server:
            await self._server.serve_forever()

    async def stop(self) -> None:
        """Stop the relay server (idempotent, concurrency-safe).

        Uses ``_stop_lock`` to serialize concurrent calls (e.g. signal handler
        and ``finally`` block). Each cleanup step is individually guarded so
        that a partial failure does not prevent subsequent resources from being
        released.
        """
        async with self._stop_lock:
            if self._stopped:
                return
            logger.info("Stopping Relay Server...")
            self._running = False

            # Cancel all heartbeat tasks
            for task in self._heartbeat_tasks.values():
                task.cancel()
            self._heartbeat_tasks.clear()

            # Cancel pending commands
            for future in self._pending_commands.values():
                if not future.done():
                    future.cancel()
            self._pending_commands.clear()

            # Close all instances
            try:
                await self.registry.close_all()
            except Exception:
                logger.exception("Error closing instances")

            # Stop cache cleanup
            try:
                await self.request_cache.stop()
            except Exception:
                logger.exception("Error stopping request cache")

            # Close server
            if self._server:
                try:
                    self._server.close()
                    await self._server.wait_closed()
                except Exception:
                    logger.exception("Error closing server")

            self._stopped = True
            logger.info("Relay Server stopped")

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Handle a new connection (Unity or CLI)"""
        peername = writer.get_extra_info("peername")
        logger.debug(f"New connection from {peername}")

        try:
            # Read first message to determine connection type
            first_msg = await asyncio.wait_for(read_frame(reader), timeout=10.0)
            msg_type = first_msg.get("type")

            if msg_type == MessageType.REGISTER.value:
                await self._handle_unity_connection(reader, writer, first_msg)
            elif msg_type in (
                MessageType.REQUEST.value,
                MessageType.LIST_INSTANCES.value,
                MessageType.SET_DEFAULT.value,
            ):
                await self._handle_cli_message(writer, first_msg)
                # CLI connections are one-shot
            else:
                logger.warning(f"Unknown message type: {msg_type}")

        except TimeoutError:
            logger.warning(f"Connection timeout from {peername}")
        except asyncio.IncompleteReadError:
            logger.debug(f"Connection closed by {peername}")
        except Exception as e:
            logger.error(f"Error handling connection from {peername}: {e}")
        finally:
            if not writer.is_closing():
                writer.close()
                await writer.wait_closed()

    # ===== Unity Connection Handling =====

    async def _handle_unity_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        register_msg: dict[str, Any],
    ) -> None:
        """Handle a Unity Editor connection"""
        # Validate protocol version
        protocol_version = register_msg.get("protocol_version", "")
        if protocol_version != PROTOCOL_VERSION:
            response = RegisteredMessage(
                success=False,
                error={
                    "code": ErrorCode.PROTOCOL_VERSION_MISMATCH.value,
                    "message": f"Unsupported protocol version: {protocol_version}. Expected: {PROTOCOL_VERSION}",
                },
            )
            await write_frame(writer, response.to_dict())
            return

        # Register instance
        instance_id = register_msg.get("instance_id", "")
        raw_bridge_version = register_msg.get("bridge_version", "")
        bridge_version = raw_bridge_version if isinstance(raw_bridge_version, str) else ""
        if len(bridge_version) > 64:
            bridge_version = ""
        instance = await self.registry.register(
            instance_id=instance_id,
            project_name=register_msg.get("project_name", ""),
            unity_version=register_msg.get("unity_version", ""),
            capabilities=register_msg.get("capabilities", []),
            reader=reader,
            writer=writer,
            bridge_version=bridge_version,
        )

        # No await between register() and this try: from here on, `finally` undoes the registration
        heartbeat_task = asyncio.create_task(self._heartbeat_loop(instance))
        self._heartbeat_tasks[instance_id] = heartbeat_task

        try:
            # Send registration response
            response = RegisteredMessage(
                success=True,
                heartbeat_interval_ms=HEARTBEAT_INTERVAL_MS,
            )
            await write_frame(writer, response.to_dict())

            # Handle messages from Unity
            while self._running and instance.is_connected:
                try:
                    msg = await asyncio.wait_for(
                        read_frame(reader),
                        timeout=HEARTBEAT_TIMEOUT_MS / 1000,
                    )
                    await self._handle_unity_message(instance, msg)
                except TimeoutError:
                    # Don't disconnect here — let _heartbeat_loop handle retries via PING/PONG.
                    # The read timeout just means no messages arrived; the heartbeat loop
                    # independently tracks liveness with 3-retry logic.
                    continue
        finally:
            # A newer connection may already own instance_id (takeover): clean up only our own
            heartbeat_task.cancel()
            if self._heartbeat_tasks.get(instance_id) is heartbeat_task:
                del self._heartbeat_tasks[instance_id]

            # Use grace period for RELOADING instances
            await self.registry.disconnect_with_grace_period(instance, self.reload_grace_period_ms)

    async def _handle_unity_message(
        self,
        instance: UnityInstance,
        msg: dict[str, Any],
    ) -> None:
        """Handle a message from Unity"""
        msg_type = msg.get("type")
        instance.update_heartbeat()

        if msg_type == MessageType.STATUS.value:
            status_str = msg.get("status", "")
            detail = _sanitize_detail(msg.get("detail"))
            try:
                status = InstanceStatus(status_str)
                old_status = instance.status
                instance.set_status(status, detail)
                # Process queued commands when Unity transitions from BUSY to READY
                if old_status == InstanceStatus.BUSY and status == InstanceStatus.READY:
                    await self._process_queue(instance)
            except ValueError:
                logger.warning("Unknown status: %s", status_str)

        elif msg_type == MessageType.COMMAND_RESULT.value:
            request_id = msg.get("id", "")
            logger.info(f"COMMAND_RESULT received: id={request_id}")
            logger.info(f"Pending commands: {list(self._pending_commands.keys())}")
            if request_id in self._pending_commands:
                future = self._pending_commands.pop(request_id)
                if not future.done():
                    logger.info(f"Resolving command result for {request_id}")
                    future.set_result(msg)
            else:
                # Late result (already timed out)
                logger.warning(f"Ignoring late COMMAND_RESULT for {request_id} (not in pending)")

        elif msg_type == MessageType.PONG.value:
            # Heartbeat response - signal the waiting heartbeat loop
            if instance.instance_id in self._pending_pongs:
                self._pending_pongs[instance.instance_id].set()
                logger.debug(f"PONG received from {instance.instance_id}")

        else:
            logger.warning(f"Unknown Unity message type: {msg_type}")

    async def _heartbeat_loop(self, instance: UnityInstance) -> None:
        """
        Send periodic heartbeats to Unity instance.

        Implements:
        - Single Outstanding PING: Wait for PONG before sending next PING
        - 3 consecutive failures → DISCONNECTED
        - Extended timeout during RELOADING state
        """
        consecutive_failures = 0

        try:
            while self._running:
                # Wait before sending next PING
                await asyncio.sleep(HEARTBEAT_INTERVAL_MS / 1000)

                if instance.writer is None or not instance.is_connected:
                    break

                if await self._ping(instance, instance.writer):
                    consecutive_failures = 0
                    continue

                consecutive_failures += 1
                logger.warning(
                    f"Heartbeat failed for {instance.instance_id} ({consecutive_failures}/{HEARTBEAT_MAX_RETRIES})"
                )
                if consecutive_failures >= HEARTBEAT_MAX_RETRIES:
                    logger.error(f"No heartbeat, disconnecting {instance.instance_id}")
                    self._abort_connection(instance)
                    break

        except asyncio.CancelledError:
            pass

    async def _ping(self, instance: UnityInstance, writer: asyncio.StreamWriter) -> bool:
        """Send one PING and wait for its PONG (Single Outstanding PING)."""
        instance_id = instance.instance_id
        timeout_ms = RELOAD_TIMEOUT_MS if instance.status == InstanceStatus.RELOADING else HEARTBEAT_TIMEOUT_MS

        pong_event = asyncio.Event()
        self._pending_pongs[instance_id] = pong_event
        try:
            # Sending is inside the timeout: it blocks when the peer stops reading
            async with asyncio.timeout(timeout_ms / 1000):
                await write_frame(writer, PingMessage().to_dict())
                logger.debug(f"PING sent to {instance_id}")
                await pong_event.wait()
            logger.debug(f"Heartbeat OK for {instance_id}")
            return True
        except TimeoutError:
            return False
        except Exception as e:
            logger.warning(f"Failed to send heartbeat to {instance_id}: {e}")
            return False
        finally:
            # Cleanup pending pong (unless a newer connection replaced it)
            if self._pending_pongs.get(instance_id) is pong_event:
                del self._pending_pongs[instance_id]

    @staticmethod
    def _abort_connection(instance: UnityInstance) -> None:
        """Drop the socket; the connection handler then sees EOF and unregisters the instance.

        abort() instead of close(): close() waits for unsent data, which a dead peer never reads.
        """
        if instance.writer is not None:
            instance.writer.transport.abort()

    async def _process_queue(self, instance: UnityInstance) -> None:
        """
        Process the next command in the instance's queue.
        Called after a command completes.
        """
        if not instance.queue_enabled or not instance.command_queue:
            return

        # Get next command from queue
        queued_cmd = instance.dequeue_command()
        if not queued_cmd:
            return

        # Check if the future is still valid (not cancelled/timed out)
        if queued_cmd.future.done():
            logger.debug(f"Skipping already-done queued command: {queued_cmd.request_id}")
            # Recursively process next in queue
            await self._process_queue(instance)
            return

        logger.info(f"Processing queued command: {queued_cmd.request_id}")

        # Execute the queued command
        result = await self._execute_command(
            request_id=queued_cmd.request_id,
            instance_id=instance.instance_id,
            command=queued_cmd.command,
            params=queued_cmd.params,
            timeout_ms=queued_cmd.timeout_ms,
        )

        # Set the result on the future
        if not queued_cmd.future.done():
            queued_cmd.future.set_result(result)

    # ===== CLI Message Handling =====

    async def _handle_cli_message(
        self,
        writer: asyncio.StreamWriter,
        msg: dict[str, Any],
    ) -> None:
        """Handle a CLI message"""
        msg_type = msg.get("type")
        request_id = msg.get("id", "")

        if msg_type == MessageType.LIST_INSTANCES.value:
            response = InstancesMessage(
                id=request_id,
                success=True,
                data={"instances": self.registry.list_all()},
            )
            await write_frame(writer, response.to_dict())

        elif msg_type == MessageType.SET_DEFAULT.value:
            instance_id = msg.get("instance", "")
            success = self.registry.set_default(instance_id)
            if success:
                response = ResponseMessage(
                    id=request_id,
                    success=True,
                    data={"message": f"Default instance set to {instance_id}"},
                )
            else:
                response = ErrorMessage.from_code(
                    request_id,
                    ErrorCode.INSTANCE_NOT_FOUND,
                    f"Instance not found: {instance_id}. Check available instances with 'u instances'.",
                )
            await write_frame(writer, response.to_dict())

        elif msg_type == MessageType.REQUEST.value:
            response = await self._handle_request(msg)
            await write_frame(writer, response)

        else:
            response = ErrorMessage.from_code(
                request_id,
                ErrorCode.PROTOCOL_ERROR,
                f"Unknown message type: {msg_type}",
            )
            await write_frame(writer, response.to_dict())

    async def _handle_request(self, msg: dict[str, Any]) -> dict[str, Any]:
        """Handle a REQUEST message from CLI"""
        request_id = msg.get("id", "")
        instance_id = msg.get("instance")
        command = msg.get("command", "")
        params = msg.get("params", {})
        timeout_ms = msg.get("timeout_ms", COMMAND_TIMEOUT_MS)

        # Use request cache for idempotency
        return await self.request_cache.handle_request(
            request_id,
            lambda: self._execute_command(request_id, instance_id, command, params, timeout_ms),
        )

    def _get_instance_or_error(
        self,
        request_id: str,
        instance_id: str | None,
    ) -> UnityInstance | None | dict[str, Any]:
        """Resolve instance; returns instance, None (not found), or error dict (ambiguous)."""
        try:
            instance = self.registry.get_instance_for_request(instance_id)
        except AmbiguousInstanceError as e:
            return ErrorMessage.from_code(
                request_id,
                ErrorCode.AMBIGUOUS_INSTANCE,
                str(e),
            ).to_dict()
        return instance

    def _instance_needs_wait(self, instance: UnityInstance) -> bool:
        return instance.status in (InstanceStatus.RELOADING, InstanceStatus.DISCONNECTED) or not instance.is_connected

    async def _wait_for_instance(
        self,
        request_id: str,
        instance_id: str | None,
    ) -> UnityInstance | dict[str, Any]:
        """Wait for a Unity instance to become ready."""
        max_wait_ms = 15000
        poll_interval_ms = 250
        waited_ms = 0

        while waited_ms < max_wait_ms:
            result = self._get_instance_or_error(request_id, instance_id)
            if isinstance(result, dict):
                return result

            if result is None:
                if not self._should_wait_for_missing(request_id, instance_id, waited_ms):
                    return ErrorMessage.from_code(
                        request_id,
                        ErrorCode.INSTANCE_NOT_FOUND,
                        f"Instance not found: {instance_id}. Check available instances with 'u instances'.",
                    ).to_dict()
            elif not self._instance_needs_wait(result):
                break
            elif waited_ms == 0:
                logger.info(f"[{request_id}] Instance not ready ({result.status}), waiting...")

            await asyncio.sleep(poll_interval_ms / 1000)
            waited_ms += poll_interval_ms

        return self._validate_waited_instance(request_id, instance_id, waited_ms)

    def _validate_waited_instance(
        self,
        request_id: str,
        instance_id: str | None,
        waited_ms: int,
    ) -> UnityInstance | dict[str, Any]:
        """Final check after polling loop."""
        result = self._get_instance_or_error(request_id, instance_id)
        if isinstance(result, dict):
            return result
        if result is None:
            return ErrorMessage.from_code(
                request_id,
                ErrorCode.INSTANCE_NOT_FOUND,
                f"Instance not found after waiting {waited_ms}ms. Ensure Unity Editor has UnityBridge connected. Check with 'u instances'.",
            ).to_dict()
        if self._instance_needs_wait(result):
            status_label = result.status.value if hasattr(result.status, "value") else str(result.status)
            error_code = (
                ErrorCode.INSTANCE_RELOADING
                if result.status == InstanceStatus.RELOADING
                else ErrorCode.INSTANCE_DISCONNECTED
                if result.status == InstanceStatus.DISCONNECTED
                else ErrorCode.INSTANCE_NOT_FOUND
            )
            return ErrorMessage.from_code(
                request_id,
                error_code,
                f"Instance not ready after {waited_ms}ms: {result.instance_id} ({status_label}). Retry after a few seconds.",
            ).to_dict()
        if waited_ms > 0:
            logger.info(f"[{request_id}] Instance ready after {waited_ms}ms wait")
        return result

    def _should_wait_for_missing(
        self,
        request_id: str,
        instance_id: str | None,
        waited_ms: int,
    ) -> bool:
        """Check if we should wait for a missing instance."""
        if instance_id and is_any_instance_reloading(instance_id):
            if waited_ms == 0:
                logger.info(f"[{request_id}] Instance {instance_id} is reloading (via status file), waiting...")
            return True
        if not instance_id:
            if waited_ms == 0:
                logger.info(f"[{request_id}] No instances, waiting for reconnection...")
            return True
        return False

    async def _enqueue_command(
        self,
        request_id: str,
        instance: UnityInstance,
        command: str,
        params: dict[str, Any],
        timeout_ms: int,
    ) -> dict[str, Any]:
        """Handle BUSY instance by enqueuing or returning error."""
        if not instance.queue_enabled:
            detail_suffix = f" ({instance.status_detail})" if instance.status_detail else ""
            return ErrorMessage.from_code(
                request_id,
                ErrorCode.INSTANCE_BUSY,
                f"Instance is busy{detail_suffix}: {instance.instance_id}. Retry the command after a few seconds.",
            ).to_dict()

        future: asyncio.Future[dict[str, Any]] = asyncio.Future()
        queued_cmd = QueuedCommand(
            request_id=request_id,
            command=command,
            params=params,
            timeout_ms=timeout_ms,
            future=future,
        )

        if not instance.enqueue_command(queued_cmd):
            return ErrorMessage.from_code(
                request_id,
                ErrorCode.QUEUE_FULL,
                f"Command queue is full (max: {QUEUE_MAX_SIZE}): {instance.instance_id}. Wait for current commands to complete before sending new ones.",
            ).to_dict()

        logger.info(f"[{request_id}] Command queued for {instance.instance_id} (queue size: {instance.queue_size})")
        try:
            return await asyncio.wait_for(future, timeout=timeout_ms / 1000)
        except TimeoutError:
            return ErrorMessage.from_code(
                request_id,
                ErrorCode.TIMEOUT,
                f"Queued command timed out after {timeout_ms}ms. The command was queued but did not complete in time. Consider increasing --timeout or retrying.",
            ).to_dict()

    async def _execute_command(
        self,
        request_id: str,
        instance_id: str | None,
        command: str,
        params: dict[str, Any],
        timeout_ms: int,
    ) -> dict[str, Any]:
        """Execute a command on a Unity instance"""
        result = await self._wait_for_instance(request_id, instance_id)
        if isinstance(result, dict):
            return result
        instance = result

        if instance.capabilities and command not in instance.capabilities:
            return ErrorMessage.from_code(
                request_id,
                ErrorCode.CAPABILITY_NOT_SUPPORTED,
                f"Command '{command}' not supported by instance. Available: {', '.join(instance.capabilities)}",
            ).to_dict()

        if instance.status == InstanceStatus.BUSY:
            return await self._enqueue_command(request_id, instance, command, params, timeout_ms)

        # Send command to Unity
        cmd_msg = CommandMessage(
            id=request_id,
            command=command,
            params=params,
            timeout_ms=timeout_ms,
        )

        # Create future for response
        future: asyncio.Future[dict[str, Any]] = asyncio.Future()
        self._pending_commands[request_id] = future
        logger.info(f"Registered pending command: {request_id}")

        # Set instance to BUSY
        instance.set_status(InstanceStatus.BUSY)

        try:
            await write_frame(instance.writer, cmd_msg.to_dict())

            # Wait for response
            result = await asyncio.wait_for(
                future,
                timeout=timeout_ms / 1000,
            )

            # Convert COMMAND_RESULT to RESPONSE
            return ResponseMessage(
                id=request_id,
                success=result.get("success", False),
                data=result.get("data"),
                error=result.get("error"),
                relay_version=self._relay_version,
                bridge_version=instance.bridge_version,
            ).to_dict()

        except TimeoutError:
            return ErrorMessage.from_code(
                request_id,
                ErrorCode.TIMEOUT,
                f"Command timed out after {timeout_ms}ms. The command did not complete in time. Consider increasing --timeout or retrying.",
            ).to_dict()

        except Exception as e:
            return ErrorMessage.from_code(
                request_id,
                ErrorCode.INTERNAL_ERROR,
                str(e),
            ).to_dict()

        finally:
            # Reset instance status — only reset detail-less BUSY (set by Relay for command tracking).
            # detail-bearing BUSY (e.g. "compiling") is managed by Unity and reset via STATUS ready.
            if instance.status == InstanceStatus.BUSY and not instance.status_detail:
                instance.set_status(InstanceStatus.READY)

            # Cleanup pending command
            self._pending_commands.pop(request_id, None)

            # Process queued commands
            await self._process_queue(instance)


async def run_server(
    host: str,
    port: int,
    reload_grace_period_ms: int = RELOAD_GRACE_PERIOD_MS,
) -> None:
    """Run the relay server with graceful shutdown"""
    server = RelayServer(
        host=host,
        port=port,
        reload_grace_period_ms=reload_grace_period_ms,
    )

    if sys.platform != "win32":
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(server.stop()))

    try:
        await server.start()
    except asyncio.CancelledError:
        pass
    finally:
        await server.stop()


def _resolve_log_dir() -> Path:
    """Resolve log directory (evaluated at call time).

    Priority:
    1. XDG_STATE_HOME (explicit override, all platforms)
    2. Windows: %LOCALAPPDATA%/unity-cli/logs
    3. Unix: ~/.local/state/unity-cli/logs
    """
    env_override = os.environ.get("XDG_STATE_HOME")
    if env_override:
        return Path(env_override) / "unity-cli" / "logs"

    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            local_app_data = str(Path.home() / "AppData" / "Local")
        return Path(local_app_data) / "unity-cli" / "logs"

    state_home = Path.home() / ".local" / "state"
    return state_home / "unity-cli" / "logs"


def get_log_path() -> Path:
    """Return the relay log file path."""
    return _resolve_log_dir() / "relay.log"


def _resolve_log_level(debug_flag: bool) -> int:
    """Resolve log level from CLI flag or UNITY_CLI_LOG env var.

    --debug flag takes highest precedence.
    UNITY_CLI_LOG accepts: DEBUG, INFO, WARNING, ERROR, CRITICAL.
    Invalid values fall back to INFO.
    """
    if debug_flag:
        return logging.DEBUG
    env_level = os.environ.get("UNITY_CLI_LOG", "").upper()
    if env_level in _VALID_LOG_LEVELS:
        return getattr(logging, env_level)
    return logging.INFO


def _setup_logging(level: int) -> None:
    """Configure stderr + rotating file logging.

    File handler creation is best-effort: if the log directory cannot be
    created or the file cannot be opened, logging falls back to stderr only.
    """
    handlers: list[logging.Handler] = [logging.StreamHandler()]

    try:
        log_path = get_log_path()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            delay=True,
        )
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handlers.append(file_handler)
    except OSError as e:
        # Fall back to stderr-only; warn after basicConfig sets up the handler
        logging.basicConfig(level=level, format=LOG_FORMAT, handlers=handlers, force=True)
        logger.warning(f"Failed to set up file logging: {e}")
        return

    logging.basicConfig(level=level, format=LOG_FORMAT, handlers=handlers, force=True)


def main() -> None:
    """CLI entry point"""
    parser = argparse.ArgumentParser(description="Unity Bridge Relay Server")
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Host to bind to (default: {DEFAULT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Port to listen on (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--reload-grace-period",
        type=int,
        default=RELOAD_GRACE_PERIOD_MS,
        metavar="MS",
        help=f"Grace period (ms) before removing reloading instance (default: {RELOAD_GRACE_PERIOD_MS})",
    )

    args = parser.parse_args()

    # Setup logging
    log_level = _resolve_log_level(args.debug)
    _setup_logging(log_level)

    # Run server
    try:
        asyncio.run(
            run_server(
                args.host,
                args.port,
                reload_grace_period_ms=args.reload_grace_period,
            )
        )
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
