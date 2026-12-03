#!/usr/bin/env python3
#/dev/cu.usbserial-BG00EAJ4
#!/usr/bin/env python3
"""
serial_to_txt.py - Log raw serial data as hexadecimal to a text file.

Install dependency:
    pip install pyserial

Edit the settings below, then run:
    python serial_to_txt.py

Press Ctrl+C to stop.
"""

import sys
import time
from datetime import datetime

import serial
import serial.tools.list_ports

# ============================ SETTINGS ============================
PORT = "/dev/cu.usbserial-BG00EAJ4"            # e.g. "COM3" (Windows), "/dev/ttyUSB0" (Linux), "/dev/tty.usbserial-XXXX" (Mac)
BAUD = 115200            # must match your device
OUTPUT_FILE = "serial_log.txt"   # or None for an auto-named file with a timestamp
BYTES_PER_LINE = 16      # hex bytes per line in the file (None = one continuous line)
DURATION = None          # stop after this many seconds, or None to run until Ctrl+C
# ==================================================================


def main():
    out_path = OUTPUT_FILE or datetime.now().strftime("serial_%Y%m%d_%H%M%S.txt")

    try:
        ser = serial.Serial(PORT, BAUD, timeout=0.1)
    except serial.SerialException as e:
        print(f"Could not open {PORT}: {e}", file=sys.stderr)
        print("\nAvailable ports:")
        ports = list(serial.tools.list_ports.comports())
        if not ports:
            print("  (none found)")
        for p in ports:
            print(f"  {p.device}  -  {p.description}")
        return 1

    print(f"Logging {PORT} @ {BAUD} baud -> {out_path}  (Ctrl+C to stop)")

    start = time.time()
    total = 0
    col = 0  # bytes written on the current line

    with ser, open(out_path, "w", encoding="utf-8") as f:
        ser.reset_input_buffer()

        try:
            while True:
                if DURATION and (time.time() - start) >= DURATION:
                    break

                data = ser.read(ser.in_waiting or 1)  # grab whatever has arrived
                if not data:
                    continue

                for b in data:
                    f.write(f"{b:02X}")
                    total += 1
                    col += 1
                    if BYTES_PER_LINE and col >= BYTES_PER_LINE:
                        f.write("\n")
                        col = 0
                    else:
                        f.write(" ")
                f.flush()  # don't lose data if the script is killed

                print(data.hex(" ").upper())

        except KeyboardInterrupt:
            print("\nStopped by user.")
        except serial.SerialException as e:
            print(f"\nSerial error: {e}", file=sys.stderr)

    print(f"Saved {total} bytes to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())