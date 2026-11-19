"""Background serial reader; GUI code consumes its thread-safe message queue."""

import json
import queue
import threading
import time

import serial


class SerialReader:
    def __init__(self, port: str, baud_rate: int) -> None:
        self.port = port
        self.baud_rate = baud_rate
        self.messages: queue.Queue[dict] = queue.Queue()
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

    def _read_loop(self) -> None:
        while not self._stop_event.is_set():
            connection = None
            try:
                connection = serial.Serial(self.port, self.baud_rate, timeout=1)
                self.messages.put({"type": "connection", "connected": True})

                while not self._stop_event.is_set():
                    line = connection.readline()
                    if not line:
                        continue
                    try:
                        message = json.loads(line.decode("utf-8").strip())
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if isinstance(message, dict):
                        self.messages.put(message)
            except serial.SerialException:
                self.messages.put({"type": "connection", "connected": False})
                self._stop_event.wait(2)
            except Exception:
                self.messages.put({"type": "connection", "connected": False})
                self._stop_event.wait(2)
            finally:
                if connection is not None:
                    try:
                        connection.close()
                    except Exception:
                        pass

