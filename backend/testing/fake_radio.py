#!/usr/bin/env python3
"""
fake_radio.py - Pretend to be the MARTHA radio so Radio() has something to read.

It creates a virtual serial port (a pseudo-terminal) and symlinks it to PORT
(default /tmp/fake_radio, which is Radio's default port). It then streams packets
in the exact format Radio.decode_raw() expects:

    START_SEQ | timestamp (u32, BE) | packet_count (u32, BE) | payload | END_SEQ
    payload = repeated [tag_id (1 byte)] + [1 or 3 big-endian floats]

Tags are read from the same YAML file Radio uses, so IDs/names always match.

Dependencies:  pip install pyyaml
Platform:      Linux / macOS (uses pty). On Windows use WSL, or com0com + a COM port.

Run this first, then run your code with Radio(port="/tmp/fake_radio").
Press Ctrl+C to stop.
"""

import math
import os
import pty
import random
import select
import struct
import time
import tty
from pathlib import Path

import yaml

# ============================ SETTINGS ============================
PORT = "/tmp/fake_radio"          # must match Radio(port=...)
YAML_PATH = Path(__file__).resolve().parents[1] / "data_sources" / "data_names" / "data_names_v03.yaml"
SEND_RATE_HZ = 10                 # packets per second
COMMAND_MODE_TIMEOUT_S = 10       # after a command, resume streaming this long after the last one
PRINT_PACKETS = False             # print each packet's hex to the console
# ==================================================================

START_SEQ = b"\x00\x00\x00\x33"
END_SEQ = b"\x00\x00\x00\x34"


def load_tags():
    with open(YAML_PATH, encoding="utf-8") as f:
        items = yaml.safe_load(f)["data_names"]
    return {item["id"]: item for item in items}


class SignalGenerator:
    """Gives each tag its own smooth fake signal (sine wave + a little noise)."""

    def __init__(self, tags):
        self.params = {
            tag_id: (
                random.uniform(-50, 50),      # offset
                random.uniform(1, 30),        # amplitude
                random.uniform(0.05, 0.5),    # frequency (Hz)
                random.uniform(0, 6.28),      # phase
            )
            for tag_id in tags
        }

    def value(self, tag_id, t):
        offset, amp, freq, phase = self.params[tag_id]
        return offset + amp * math.sin(2 * math.pi * freq * t + phase) + random.gauss(0, 0.05)


def build_payload(tags, send_ids, gen, t):
    payload = bytearray()
    for tag_id in send_ids:
        spec = tags[tag_id]
        if spec.get("type") == "group":
            # Radio reads 3 floats for a group; the values map to spec["data"] in order
            comp_ids = list(spec.get("data", []))[:3]
            comp_ids += [tag_id] * (3 - len(comp_ids))
            values = [gen.value(c, t) for c in comp_ids]
        else:
            values = [gen.value(tag_id, t)]
        payload.append(tag_id)
        payload += struct.pack(">" + "f" * len(values), *values)
    return bytes(payload)


def main():
    tags = load_tags()

    # Component tags (like X/Y/Z) are sent inside their group, not on their own
    component_ids = {c for s in tags.values() if s.get("type") == "group" for c in s.get("data", [])}
    send_ids = [i for i in tags if isinstance(i, int) and 0 <= i <= 255 and i not in component_ids]

    # Virtual serial port
    master, slave = pty.openpty()
    tty.setraw(slave)                 # no echo / newline translation, so bytes arrive untouched
    os.set_blocking(master, False)
    if os.path.lexists(PORT):
        os.remove(PORT)
    os.symlink(os.ttyname(slave), PORT)

    print(f"Fake radio running on {PORT} ({os.ttyname(slave)})")
    print(f"Sending {len(send_ids)} tags at {SEND_RATE_HZ} Hz. Ctrl+C to stop.")

    gen = SignalGenerator(tags)
    start = time.time()
    packet_count = 0
    next_send = start
    resume_at = None                  # None = streaming; otherwise time streaming resumes
    cmd_buf = bytearray()

    try:
        while True:
            now = time.time()

            # ---- incoming commands (what Sending_commands.send_command writes) ----
            ready, _, _ = select.select([master], [], [], max(0, min(next_send - now, 0.05)))
            if ready:
                try:
                    cmd_buf += os.read(master, 1024)
                except OSError:
                    pass
                while b"\n" in cmd_buf:
                    line, _, rest = cmd_buf.partition(b"\n")
                    cmd_buf = bytearray(rest)
                    cmd = line.decode("utf-8", errors="replace").strip()
                    if not cmd:
                        continue
                    print(f"Command received: {cmd!r}")
                    resume_at = time.time() + COMMAND_MODE_TIMEOUT_S
                    try:
                        os.write(master, f"OK {cmd}\r\n".encode())
                    except (BlockingIOError, OSError):
                        pass

            # ---- resume streaming after command mode ----
            if resume_at is not None and time.time() >= resume_at:
                print("Resuming data stream")
                resume_at = None
                next_send = time.time()

            # ---- send a packet ----
            now = time.time()
            if resume_at is None and now >= next_send:
                t = now - start
                # Rotate fields to keep each generated frame within 120 bytes.
                tag = send_ids[packet_count % len(send_ids)]
                payload = build_payload(tags, [tag], gen, t)
                packet = (START_SEQ
                          + struct.pack(">II", int(t * 1000) & 0xFFFFFFFF, packet_count)
                          + payload
                          + END_SEQ)
                try:
                    os.write(master, packet)
                except BlockingIOError:
                    pass              # nobody reading; drop the packet like a real radio would
                except OSError:
                    pass
                packet_count += 1
                next_send += 1.0 / SEND_RATE_HZ
                if PRINT_PACKETS:
                    print(packet.hex(" ").upper())

    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        if os.path.lexists(PORT):
            os.remove(PORT)
        os.close(master)
        os.close(slave)


if __name__ == "__main__":
    main()