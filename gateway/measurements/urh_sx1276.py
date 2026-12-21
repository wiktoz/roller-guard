#!/usr/bin/env python3
"""URH decoder ("External Program" in the Decoding dialog) for SX1276 FSK packets of this project.

URH (2.10) passes the demodulated bits of one message ("0101...") as the last command-line
argument and shows what we print on stdout; without an argument we read stdin (tests, pipes). We find the sync word C1 94 C1 (or its inverse, if URH swapped the FSK tones), then undo
the SX1276 whitening (PN9 x^9 + x^5 + 1, seed 0x1FF, bits reversed in each byte; TI CC1101 order,
used by URH's own "Data Whitening", gives wrong bytes after the length byte) and print:

    sync (C1 94 C1) | length | payload | CRC-16

so that the Analysis tab in hex view reads e.g. "c194c1 2c 12 5a 0000 0001 ...".
Only the standard library: URH runs it with the system python3.
"""
import sys

SYNC = "110000011001010011000001"           # C1 94 C1


def pn9(n):
    key, out = 0x1FF, []
    for _ in range(n):
        out.append(int(f"{key & 0xFF:08b}"[::-1], 2))
        for _ in range(8):
            key = (key >> 1) | ((((key >> 5) ^ key) & 1) << 8)
    return out


def decode(bits):
    pos = bits.find(SYNC)
    if pos < 0:                                         # tones swapped: invert and retry
        bits = bits.translate(str.maketrans("01", "10"))
        pos = bits.find(SYNC)
    if pos < 0:
        return bits                                     # not our packet: leave it as it is
    data = bits[pos + len(SYNC):]
    raw = [int(data[i:i + 8], 2) for i in range(0, len(data) - 7, 8)]
    if not raw:
        return SYNC
    plain = [b ^ w for b, w in zip(raw, pn9(len(raw)))]
    plain = plain[: 1 + plain[0] + 2]                   # length byte, payload, CRC
    return SYNC + "".join(f"{b:08b}" for b in plain)


if __name__ == "__main__":
    bits = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
    sys.stdout.write(decode(bits.strip()))
