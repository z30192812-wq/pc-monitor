"""LAN bridge for the Wi-Fi variant of the ESP monitor.

The PC broadcasts the same JSON line that is sent over USB. The board listens
on UDP port 5005. When the board starts, it broadcasts `PCMON_DISCOVER`; this
module answers with `PCMON_HERE` so the board can report that it found the PC.
No IP address needs to be configured on the board.
"""

from __future__ import annotations

import socket

PORT = 5005
DISCOVER = b"PCMON_DISCOVER"
HERE = b"PCMON_HERE"


class UdpBridge:
    def __init__(self, port: int = PORT):
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind(("", port))
            self.sock.setblocking(False)
        except OSError:
            self.sock.close()
            raise

    def send(self, payload: bytes) -> None:
        try:
            self.sock.sendto(payload, ("255.255.255.255", self.port))
        except OSError:
            pass

    def handle_discovery(self) -> None:
        while True:
            try:
                data, addr = self.sock.recvfrom(256)
            except (BlockingIOError, OSError):
                return
            if data == DISCOVER:
                try:
                    self.sock.sendto(HERE, addr)
                except OSError:
                    pass

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass
