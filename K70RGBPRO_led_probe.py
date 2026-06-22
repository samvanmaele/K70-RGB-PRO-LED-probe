#!/usr/bin/env python3
r"""
K70 RGB PRO (0x1BC4) LED probe.
Talks directly to the keyboard's Corsair V2 / Bragi HID interface for debugging LEDs.
Requires hidapi

Usage:
    nix-shell -p 'python3.withPackages(ps: [ps.hid])' --run "sudo env PATH=\$PATH python3 K70RGBPRO_led_probe.py --color FFFFFF"
    nix-shell -p 'python3.withPackages(ps: [ps.hid])' --run "sudo env PATH=\$PATH python3 K70RGBPRO_led_probe.py --sweep --color 0000FF"
"""

import argparse
import sys
import time
import hid

VID = 0x1B1C
PID = 0x1BC4
WRITE_SIZE = 129
TIMEOUT_MS = 500

CMD_SET        = 0x01
CMD_GET        = 0x02
CMD_STOP_TX    = 0x05
CMD_BLK_W1     = 0x06
CMD_BLK_WN     = 0x07
CMD_START_TX   = 0x0D

WRITE_CMD      = 0x08
VALUE_MODE     = 0x03
MODE_SW        = 0x02
LIGHT_CTRL2    = 0x22
MODE_DIRECT    = 0x0012


def open_device():
    candidates = [d for d in hid.enumerate(VID, PID) if d.get("interface_number") == 1]
    if not candidates:
        sys.exit(f"No interface 1 found for {VID:04x}:{PID:04x}. Run `hid.enumerate()` to see.")
    info = candidates[0]
    print(f"Opening {info['path']} (interface {info['interface_number']})")
    return hid.Device(path=info["path"])

def xact(d, payload):
    buf = [0] * WRITE_SIZE
    for i, b in enumerate(payload):
        buf[1 + i] = b
    d.write(bytes(buf))
    return d.read(WRITE_SIZE, timeout=TIMEOUT_MS)

def start_transaction(d, light_ctrl, opt1=0):
    resp = xact(d, [WRITE_CMD, CMD_START_TX, opt1, light_ctrl])
    return resp[2] if resp else None

def stop_transaction(d, opt1=0):
    xact(d, [WRITE_CMD, CMD_STOP_TX, 0x01, opt1])

def set_render_mode(d, mode):
    xact(d, [WRITE_CMD, CMD_SET, VALUE_MODE, 0, mode])

def get_address(d, addr):
    resp = xact(d, [WRITE_CMD, CMD_GET, addr])
    if not resp:
        return None, None
    val = (resp[6] << 24) | (resp[5] << 16) | (resp[4] << 8) | resp[3]
    return resp[2], val

def _send_packetized(d, data):
    remaining = len(data)
    offset1, offset2 = 8, 4

    buf = [0] * WRITE_SIZE
    buf[1] = WRITE_CMD
    buf[2] = CMD_BLK_W1
    buf[4] = len(data) & 0xFF
    buf[5] = (len(data) >> 8) & 0xFF
    
    copy = min(remaining, WRITE_SIZE - offset1)
    buf[offset1:offset1 + copy] = data[0:copy]

    d.write(bytes(buf))
    last_resp = d.read(WRITE_SIZE, timeout=TIMEOUT_MS)
    
    remaining -= copy
    idx = copy

    while remaining > 0:
        buf = [0] * WRITE_SIZE
        buf[1] = WRITE_CMD
        buf[2] = CMD_BLK_WN
        buf[3] = 0x00

        copy = min(remaining, WRITE_SIZE - offset2)
        buf[offset2:offset2 + copy] = data[idx:idx + copy]

        d.write(bytes(buf))
        last_resp = d.read(WRITE_SIZE, timeout=TIMEOUT_MS)
        
        remaining -= copy
        idx += copy

    stop_transaction(d)
    return last_resp[2] if last_resp else None

def send_leds_triplets(d, total_leds, rgb, resource=LIGHT_CTRL2, index=None):
    r, g, b = rgb
    data = bytearray()
    data += bytes([MODE_DIRECT & 0xFF, MODE_DIRECT >> 8])
    
    for i in range(total_leds):
        if index is None or i == index:
            data += bytes([r, g, b])
        else:
            data += bytes([0, 0, 0])

    start_transaction(d, resource)
    return _send_packetized(d, data)

def main():
    LED_COUNT = 142
    RESOURCE = LIGHT_CTRL2

    ap = argparse.ArgumentParser(description="K70 RGB PRO LED Probe")
    ap.add_argument("--index", type=int, default=None, help="Light only this one LED index (0-based), rest off")
    ap.add_argument("--color", type=str, default="FF0000", help="Hex RGB, e.g. FF0000 for red")
    ap.add_argument("--sweep", action="store_true", help="Step through every index one by one (press enter to advance)")
    ap.add_argument("--sweep-start", type=int, default=0, help="Index to start the sweep from")
    args = ap.parse_args()

    rgb = tuple(int(args.color[i:i+2], 16) for i in (0, 2, 4))

    d = open_device()
    try:
        err, vid = get_address(d, 0x12)
        print(f"GetAddress(PID) err={err} val=0x{vid:04x}\n" if vid is not None else "GetAddress(PID) failed\n")

        set_render_mode(d, MODE_SW)

        if args.sweep:
            print("Sweep mode. Press Enter to advance")
            for i in range(args.sweep_start, LED_COUNT):
                err = send_leds_triplets(d, LED_COUNT, rgb, RESOURCE, index=i)
                ans = input(f"index {i:3d} (err={err})")
            return

        err = send_leds_triplets(d, LED_COUNT, rgb, RESOURCE, index=args.index)
        if err != 0: print(f"err={err}")

    except KeyboardInterrupt:
        pass
    finally:
        d.close()

if __name__ == "__main__":
    main()