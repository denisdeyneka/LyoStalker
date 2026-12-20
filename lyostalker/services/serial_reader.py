"""Background serial reader; GUI code consumes its thread-safe message queue."""

import json
import queue
import threading
import time
from typing import TYPE_CHECKING

import serial

if TYPE_CHECKING:
    from lyostalker.services.technical_log import TechnicalLog


class SerialReader:
    def __init__(self, port: str, baud_rate: int, technical_log: "TechnicalLog | None" = None) -> None:
        self.port = port
        self.baud_rate = baud_rate
        self.technical_log = technical_log
        self.messages: queue.Queue[dict] = queue.Queue(maxsize=2048)
        self._commands: queue.Queue[dict] = queue.Queue()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _publish(self, message: dict) -> None:
        while not self._stop_event.is_set():
            try:
                self.messages.put(message, timeout=0.2)
                return
            except queue.Full:
                continue

    def send_command(self, command: dict) -> None:
        """Queue a JSON command for the ESP32 on the shared USB serial link."""
        self._commands.put(command)

    def _send_pending_commands(self, connection: serial.Serial) -> None:
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return
            payload = json.dumps(command, ensure_ascii=True, separators=(",", ":")) + "\n"
            connection.write(payload.encode("ascii"))
            connection.flush()

    def _read_loop(self) -> None:
        while not self._stop_event.is_set():
            connection = None
            try:
                connection = serial.Serial(self.port, self.baud_rate, timeout=1)
                self._publish({"type": "connection", "connected": True})

                while not self._stop_event.is_set():
                    line = connection.readline()
                    if not line:
                        continue
                    try:
                        message = json.loads(line.decode("utf-8").strip())
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if isinstance(message, dict):
                        self._publish(message)
                        self._send_pending_commands(connection)
            except serial.SerialException as error:
                error_ref = self.technical_log.error("Serial receiver connection failed", error) if self.technical_log else None
                self._publish({"type": "connection", "connected": False, "technical_ref": error_ref, "error_type": "serial"})
                self._stop_event.wait(2)
            except Exception as error:
                error_ref = self.technical_log.error("Unexpected serial receiver error", error) if self.technical_log else None
                self._publish({"type": "connection", "connected": False, "technical_ref": error_ref, "error_type": "unexpected"})
                self._stop_event.wait(2)
            finally:
                if connection is not None:
                    try:
                        connection.close()
                    except Exception:
                        pass

