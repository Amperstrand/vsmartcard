# vpcd pthread lock fix — dogfood results (2026-11-16)

Fork: Amperstrand/vsmartcard, branch `fix/vpcd-pthread-lock`
Base: upstream master (93286a9)

## The fix

Upstream `lock.c`'s `HAVE_PTHREAD` branch has never compiled (undeclared
`r`, `PTHREAD_MUTEX_INITIALIZER` as expression). Every POSIX build ships
the no-op lock stub, so pcscd's presence thread (IFDHICCPresence → 0x04
ATR exchange) can race SCardTransmit on the same TCP stream. The fix:

1. `lock.c`: declare `int r`, use `pthread_mutex_init()` (3 lines)
2. `configure.ac`: `AC_DEFINE(HAVE_PTHREAD)` when `ax_pthread_ok` and
   not WIN32 (so the autotools build actually enters the branch)
3. `Makefile.am` (vpcd + ifd-vpcd): link `$(PTHREAD_LIBS)`,
   compile with `$(PTHREAD_CFLAGS)`

## Verification

### Build (upstream's own path)

`autoreconf -vis && ./configure && make` → `config.h` contains
`#define HAVE_PTHREAD 1`; built `libifdvpcd.so` links 4 real
`pthread_mutex_*` symbols (verified with `nm -D`). The stock build
(eofeject recipe: same source, amperstrand-326 patch, no
`-DHAVE_PTHREAD`) links 0.

### Functional (drop-in replacement)

| test | stock | fork |
|---|---|---|
| SatoChip battery (v0.14 farm member, 25 rounds) | 25/25 | 25/25 |
| SecureApplet GET_RANDOM x100 (32B, 9000) | 100/100 | 100/100 |
| Rust conformance (v0.14, 5 rounds) | 5/5 | 5/5 |
| Full nightly (spec + vectors + Rust conformance) | pass | pass |

### Production dogfood

The fork-built .so replaced both production drivers
(`libifdvpcd-jcardsim.so` + copy for the v016 stanza) on the bench.
Full nightly green (spec-vs-tag, golden vectors, Rust conformance on
both farm members) through the fork driver. The nightly timer continues
to dogfood it at 04:30 daily.

### The race itself — what we could and could not reproduce

**Source-verified**: the no-op lock is real (compile proof); the code
path is a genuine unsynchronized shared-socket access.

**Originally observed**: desync failures (SW=1084, cascading "card was
removed") occurred on 2026-11-15 before the mutex fix was deployed,
during the first farm battery runs. Those runs used the v1 adapter
(single-threaded serve loop, no reader thread) — a reply-ordering that
exposed the race window differently than the current v2 adapter.

**Could NOT reproduce in A/B testing**: we built isolated stock and
fork stanzas (same applet, same adapter, same client), ran:
- 2000-round single-client stress (no racer): stock clean
- 3000-round with SatoChip GET_STATUS (instant reply): stock clean
- 500-round with SecureApplet GET_RANDOM (50ms JVM crypto): stock clean
- 200-round with concurrent presence racer (connect/disconnect churn):
  stock clean (contention caused legitimate resets, not desync)

The race requires a very specific interleaving: pcscd's EH thread must
send its 0x04 during the driver's sendToVICC→recvFromVICC window, AND
the adapter must answer the 0x04 before the pending APDU. Linux's
FIFO socket-reader wakeup usually prevents the cross-read even without
the lock (the first-blocked reader gets the first frame). The v2
adapter's instant ATR reply (or ordered queue) further narrows the
window.

**Assessment**: the fix is architecturally correct (the lock was designed
to prevent exactly this interleaving and every build ships a no-op).
The original desyncs were real. The race is narrow enough that
userspace stress testing on localhost with our adapter architecture
cannot reliably reproduce it — but "hard to reproduce" is not "safe";
the fix costs nothing and eliminates the entire class.

## Files

- `virtualsmartcard/src/vpcd/lock.c` — 3-line compile fix
- `virtualsmartcard/configure.ac` — AC_DEFINE wiring
- `virtualsmartcard/src/vpcd/Makefile.am` — pthread flags
- `virtualsmartcard/src/ifd-vpcd/Makefile.am` — pthread flags
- `tests/vpcd_lock_stress.py` — stress harness
- `tests/presence_racer.py` — presence-pressure harness
