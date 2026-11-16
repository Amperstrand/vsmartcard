#!/usr/bin/env python3
"""Presence racer — drives IFDHICCPresence via rapid reconnect cycles.

Run alongside vpcd_lock_stress.py in another terminal:
    python3 vpcd_lock_stress.py --reader "..." --rounds 300 &
    python3 presence_racer.py --reader "..." &
"""
import argparse
import sys
import time

from smartcard.CardConnection import CardConnection
from smartcard.Exceptions import (CardConnectionException,
                                  NoCardException,
                                  SmartcardException)
from smartcard.System import readers

AID = bytes.fromhex("B00B5111FF01")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reader", required=True)
    ap.add_argument("--duration", type=float, default=60.0)
    args = ap.parse_args()

    r = [x for x in readers() if args.reader in str(x)]
    if not r:
        print("reader not found")
        return 1
    r = r[0]

    deadline = time.time() + args.duration
    cycles = errors = 0
    while time.time() < deadline:
        try:
            c = r.createConnection()
            c.connect(CardConnection.T1_protocol)
            # SELECT forces a real card interaction
            _, s1, s2 = c.transmit(
                [0x00, 0xA4, 0x04, 0x00, len(AID)] + list(AID))
            c.disconnect()
            cycles += 1
        except (CardConnectionException, NoCardException):
            errors += 1
        except SmartcardException:
            errors += 1
        time.sleep(0.005)

    print("presence_racer: %d cycles, %d errors" % (cycles, errors))
    return 0


if __name__ == "__main__":
    sys.exit(main())
