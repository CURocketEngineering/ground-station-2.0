import struct
import time

from collections import deque

from .serial_transport import SerialTransport
from .DataSource import DataSource
from .data_names.registry import load_fields


class RadioDataSource(SerialTransport, DataSource):
    """Decode one MARTHA frame per poll. TIMESTAMP is header time in milliseconds.

    Header time defaults to ms for legacy captures. Select s explicitly if
    the transmitter counts seconds. Payload values are big-endian float32.
    """

    START_SEQUENCE = b"\x00\x00\x00\x33"
    END_SEQUENCE = b"\x00\x00\x00\x34"
    MAX_RX_BUFFER_BYTES = 65536

    def __init__(self, field_definitions=None, baudrate=57600, timeout=0,
                 port=None, write_timeout=1.0, *, timestamp_unit="ms"):
        super().__init__(baudrate, timeout, port, write_timeout)
        self.streaming = True
        self.fields = {}
        if timestamp_unit not in ("ms", "s"):
            raise ValueError("timestamp_unit must be 'ms' or 's'")
        self.timestamp_scale = 1000 if timestamp_unit == "s" else 1
        if field_definitions is None:
            field_definitions = load_fields()
        entries = {field["id"]: field for field in field_definitions}

        for field in field_definitions:
            identifier = field["id"]
            if not isinstance(identifier, int) or not 0 <= identifier <= 255 or identifier in self.fields:
                raise ValueError("Radio IDs must be unique bytes (0..255)")
            if field.get("type") == "group":
                components = field["data"]
                if len(components) != 3 or any(entries.get(i, {}).get("type") != "single" for i in components):
                    raise ValueError(f"Invalid component IDs for group {identifier}")
                names = [entries[i]["name"] for i in components]
            else:
                names = list(field.get("components") or [field["name"]])
            if not all(isinstance(n, str) and n for n in names) or len(names) != len(set(names)):
                raise ValueError("Component names must be unique nonempty strings")
            # Header and tagged metadata can coexist without overwriting one another.
            names = ["PAYLOAD_" + name if name in ("TIMESTAMP", "NUM_PACKETS_SENT") else name
                     for name in names]
            self.fields[identifier] = (names, struct.Struct(">" + "f" * len(names)))
        if not self.fields:
            raise ValueError("Provide the transmitter field definitions first")
        self._rx_buffer = bytearray()
        self._packet_window = deque(maxlen=100)
        self._last_packet_number = None
        self.dropped_bytes = 0
        self.malformed_packets = 0

    def disconnect(self):
        super().disconnect()
        # Also called by the inherited connect() before opening a new port.
        if hasattr(self, "_rx_buffer"):
            self._rx_buffer.clear()
            self._packet_window.clear()
            self._last_packet_number = None
            self.dropped_bytes = 0
            self.malformed_packets = 0

    def feed_bytes(self, data: bytes) -> None:
        """Feed raw bytes without hardware, then call get_data() to parse them."""
        self._rx_buffer.extend(data)
        overflow = len(self._rx_buffer) - self.MAX_RX_BUFFER_BYTES
        if overflow > 0:
            del self._rx_buffer[:overflow]
            self.dropped_bytes += overflow

    def get_data(self) -> dict[str, int | float] | None:
        if self.is_connected():
            self.feed_bytes(self.read_bytes())
        # One complete packet per call, including when bytes are already buffered.
        while self._align():
            if len(self._rx_buffer) < 12:
                return None
            timestamp, sequence = struct.unpack_from(">II", self._rx_buffer, 4)
            cursor = 12
            result = {"TIMESTAMP": timestamp * self.timestamp_scale, "NUM_PACKETS_SENT": sequence}
            while True:
                if len(self._rx_buffer) - cursor < 4:
                    return None
                marker = self._rx_buffer[cursor:cursor + 4]
                if marker == self.END_SEQUENCE:
                    del self._rx_buffer[:cursor + 4]
                    self._update_packet_retention(sequence)
                    return result
                # A fresh header at a field boundary means a truncated packet.
                if marker == self.START_SEQUENCE:
                    del self._rx_buffer[:cursor]
                    self.malformed_packets += 1
                    break
                identifier = self._rx_buffer[cursor]
                definition = self.fields.get(identifier)
                if definition is None:
                    # Unknown group sizes cannot safely be guessed as scalars.
                    self.last_error = f"Unknown radio ID {identifier}; verify field definitions"
                    self.malformed_packets += 1
                    del self._rx_buffer[:1]
                    break
                names, decoder = definition
                if cursor + 1 + decoder.size + len(self.END_SEQUENCE) > 120:
                    self.malformed_packets += 1
                    del self._rx_buffer[:1]
                    break
                if len(self._rx_buffer) < cursor + 1 + decoder.size:
                    return None
                values = decoder.unpack_from(self._rx_buffer, cursor + 1)
                result.update(zip(names, values))
                cursor += 1 + decoder.size
        return None

    def _align(self) -> bool:
        index = self._rx_buffer.find(self.START_SEQUENCE)
        if index < 0:
            excess = max(0, len(self._rx_buffer) - 3)
            if excess:
                self.dropped_bytes += excess
                del self._rx_buffer[:excess]
            return False
        if index:
            self.dropped_bytes += index
            del self._rx_buffer[:index]
        return True

    def _update_packet_retention(self, sequence):
        if self._last_packet_number is not None:
            delta = (sequence - self._last_packet_number) & 0xFFFFFFFF
            if delta == 0:
                return  # duplicate
            if delta >= 0x80000000:
                # Backwards counter: transmitter restart or out-of-order data.
                self._packet_window.clear()
            else:
                # At most 100 appends even on huge sequence jumps.
                self._packet_window.extend([0] * min(delta - 1, 100))
        self._packet_window.append(1)
        self._last_packet_number = sequence

    def get_packet_retention_ratio(self) -> float:
        return sum(self._packet_window) / len(self._packet_window) if self._packet_window else 1.0

    def toggle_streaming(self):
        if self.streaming:
            self.streaming = False
        else:
            self.streaming = True

    def send_multiple_commands(self, commands: list):
        for command in commands:
            if not self.send_command(command):
                return False
            time.sleep(0.3)
        return True

    def enter_command_mode(self):
        self.streaming = False
        if self.send_command("ccc"):
            print("entered command mode")
            return True
        else:
            return False

    def exit_command_mode(self):
        self.streaming = True
        print("wait for MARTHA to resume sending data (10 seconds)")
        return True

    exit_commad_mode = exit_command_mode
