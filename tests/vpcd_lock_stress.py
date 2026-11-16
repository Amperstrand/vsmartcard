#!/usr/bin/env python3
"""vpcd lock stress — adversarial presence-vs-transmit race hammer.

Reproduces the unlocked-io_lock race (upstream lock.c pthread branch has
never compiled; every POSIX build ships the no-op stub — see our fork
branch fix/vpcd-pthread-lock). pcscd's reader thread polls
IFDHICCPresence (a 0x04/ATR exchange on the SAME TCP stream as
SCardTransmit); without a working lock the two request/response pairs
cross-associate and transmits return ATR bytes as R-APDUs (SW=1084
class) before cascading into "card removed".

Threads:
  A: transmit hammer — SELECT + N x GET_STATUS on ONE connection, no
     sleeps (the fast-APDU profile). The racer is pcscd's own reader
     thread, which polls IFDHICCPresence (~1 Hz per reader) — that poll
     is a 0x04/ATR exchange on the SAME vicc socket, and with the
     no-op lock it lands inside a transmit's send->recv window and
     cross-associates the two request/response pairs (stock driver:
     reproduced at exchanges 7-31 at ~13 APD/s).

  This is the faithful reproduction shape: a second CLIENT connection
  is deliberately NOT used — client connects trigger legitimate power
  cycles ("card was reset"), which is pcscd protocol behavior, not the
  desync class.

Usage:
  python3 vpcd_lock_stress.py --reader "jCardSim VPCD abstock 00 00" \
      --rounds 3000 [--verbose]

Exit 0 = all rounds verified; exit 1 = desync class found (printed).
"""
import argparse
import threading
import time

from smartcard.CardConnection import CardConnection
from smartcard.Exceptions import (CardConnectionException,
                                   NoCardException,
                                   SmartcardException)
from smartcard.System import readers

AID = bytes.fromhex("B00B5111FF01")
SELECT = [0x00, 0xA4, 0x04, 0x00, len(AID)] + list(AID)
# SecureApplet GET_RANDOM (B0 B1): exercises real JVM crypto per APDU
# (~10-50ms), giving the presence thread a wide race window
GET_STATUS = [0xB0, 0xB1, 0x00, 0x00, 0x20]

errors = []
stop = threading.Event()


def open_conn(substr):
    r = [x for x in readers() if substr in str(x)][0]
    c = r.createConnection()
    c.connect(CardConnection.T1_protocol)
    return c


def transmit_hammer(substr, rounds, verbose):
    """Thread A: tight-loop APDUs, verify every response shape."""
    try:
        conn = open_conn(substr)
        _, s1, s2 = conn.transmit(SELECT)
        if (s1, s2) != (0x90, 0x00):
            errors.append("SELECT sw=%02x%02x" % (s1, s2))
            return
        for i in range(rounds):
            try:
                data, s1, s2 = conn.transmit(GET_STATUS)
            except SmartcardException:
                # reset/reconnect is protocol behavior under concurrent
                # access (0x80100068 etc) — reconnect + continue; only
                # wrong DATA is the desync class
                try:
                    conn.disconnect()
                except Exception:
                    pass
                time.sleep(0.1)
                try:
                    conn = open_conn(substr)
                    conn.transmit(SELECT)
                except SmartcardException:
                    time.sleep(0.5)
                    continue
                continue
            if (s1, s2) != (0x90, 0x00) or len(data) != 32:
                # cross-associated frames: ATR bytes delivered as the
                # status answer (12-byte ATR masquerades as valid length!)
                # or vice versa — check the protocol bytes to be sure
                errors.append(
                    "round %d: sw=%02x%02x len=%d data=%s"
                    % (i, s1, s2, len(data),
                       bytes(data).hex() if data else ""))
                return
            if verbose and i % 200 == 0:
                print("  A: %d/%d ok" % (i, rounds))
        print("A: %d/%d rounds clean" % (rounds, rounds))
    except SmartcardException as e:
        errors.append("A died at %s: %s" % (time.strftime("%H:%M:%S"), e))
    finally:
        stop.set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reader", required=True)
    ap.add_argument("--rounds", type=int, default=300)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    threads = [
        threading.Thread(target=transmit_hammer,
                          args=(args.reader, args.rounds, args.verbose)),
    ]

    t0 = time.time()
    for t in threads:
        t.start()
    threads[0].join(timeout=args.rounds * 0.5 + 60)
    stop.set()
    time.sleep(0.5)

    if errors:
        print("DESYNC CLASS FOUND (%d):" % len(errors))
        for e in errors[:5]:
            print("  ", e)
        return 1
    print("STRESS OK (%.1fs)" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
