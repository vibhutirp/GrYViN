"""Stream ingestor: company WebSocket stream -> SQLite, forever.

    python3 -I ground/ingestor.py                 # run until Ctrl-C
    python3 -I ground/ingestor.py --seconds 30    # smoke test
    python3 -I ground/ingestor.py --status        # what the database holds

Read-only against the server and free: it mints ws tickets, reads the stream,
and backfills over GET /v1/company/stream. It never posts an action and never
pulls the metered state snapshot unless --snapshot is given.

State machine (protocol section 4):
  ticket -> connect(after_seq = stored cursor) -> hello
    hello epoch differs, or its latest_seq is behind ours -> new epoch, cursor 0,
        backfill the whole retained ring over HTTP
    hello reports eviction past our cursor -> record the gap, carry on
  live frames -> store; a jump in seq or a stream_lagged frame -> HTTP backfill
  socket lost or silent -> fresh ticket, reconnect after 0.5/1/2/5 s
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config                                              # noqa: E402
from store import Store                                    # noqa: E402
from ws_client import WsClient, WsClosed, WsError          # noqa: E402

RECONNECT_BACKOFF_S = (0.5, 1.0, 2.0, 5.0)
SILENCE_LIMIT_S = 45.0          # a pulse arrives every tick; this long without one is a dead link
RECV_POLL_S = 2.0


class Ingestor:
    def __init__(self, api, store, ws_base, connect=WsClient.connect, sleep=time.sleep,
                 clock=time.monotonic, log=None, silence_limit_s=SILENCE_LIMIT_S):
        self.api = api
        self.store = store
        self.ws_base = ws_base.rstrip("/")
        self._connect = connect
        self._sleep = sleep
        self._clock = clock
        self._log = log or (lambda msg: print(msg, flush=True))
        self.silence_limit_s = silence_limit_s
        self.stop = False
        self._got_hello = False
        self.contiguous = True      # cleared if the server's seq turns out to have holes
        self.stats = {"connects": 0, "packets": 0, "backfilled": 0, "gaps": 0, "epoch_resets": 0}

    # -- cursor helpers --------------------------------------------------------
    def _cursor(self):
        return self.store.cursor() or (None, 0)

    def _new_epoch(self, epoch, tick, why):
        old_epoch, old_seq = self._cursor()
        if old_epoch is not None and old_epoch == epoch:
            # Same epoch number but the sequence restarted: keep the old rows
            # out of the way so the new packets do not collide with them.
            archived = self.store.archive_epoch(epoch)
            why += "; old rows kept as epoch %d" % archived
        self.store.begin_epoch(epoch, tick, why)
        self.stats["epoch_resets"] += 1
        self.store.kv_set("resync_needed", {"epoch": epoch, "tick": tick, "why": why})
        self._log("[ingest] NEW STREAM EPOCH %s at tick %s (%s); cursor reset to 0" % (epoch, tick, why))

    # -- HTTP backfill ---------------------------------------------------------
    def backfill(self, reason):
        """Pull everything after the cursor over HTTP. Returns packets added."""
        added = 0
        for _ in range(64):                                 # bounded: 64 pages of 1000
            epoch, last = self._cursor()
            page = self.api.stream_page(last, 1000)
            # The ICD lists stream_epoch on this page; the live server omits it.
            # Without it we trust the epoch the last hello gave us.
            p_epoch = page.get("stream_epoch")
            latest = page.get("latest_seq")
            if epoch is None:
                if p_epoch is None:
                    return added                            # no epoch known yet: wait for a hello
                self.store.begin_epoch(p_epoch, page.get("current_tick"), "first contact (http)")
                epoch, last = p_epoch, 0
            elif (p_epoch is not None and p_epoch != epoch) or (latest is not None and latest < last):
                self._new_epoch(epoch if p_epoch is None else p_epoch, page.get("current_tick"),
                                "seen during backfill")
                continue                                    # ask again from seq 0
            packets = page.get("packets") or []
            lo = page.get("min_available_seq")
            if lo is not None and lo > last + 1 and self.contiguous:
                self._skip_evicted(epoch, last, lo, "evicted before backfill (%s)" % reason,
                                   page.get("current_tick"))
            n = self.store.add_packets(epoch, packets)
            added += n
            if not page.get("has_more") or not packets:
                break
        self.stats["backfilled"] += added
        if added:
            self._log("[ingest] backfilled %d packets (%s)" % (added, reason))
        return added

    # -- frames ----------------------------------------------------------------
    def _on_hello(self, hello):
        epoch, last = self._cursor()
        h_epoch, h_latest = hello.get("stream_epoch"), hello.get("latest_seq")
        self.store.kv_set("hello", hello)
        if hello.get("company_id"):
            self.store.kv_set("company_id", hello["company_id"])
        if epoch is None:
            self.store.begin_epoch(h_epoch, hello.get("current_tick"), "first contact")
            epoch, last = h_epoch, 0
        elif h_epoch != epoch or (h_latest is not None and h_latest < last):
            self._new_epoch(h_epoch, hello.get("current_tick"),
                            "hello epoch %s latest_seq %s vs stored epoch %s seq %s"
                            % (h_epoch, h_latest, epoch, last))
            self.backfill("epoch reset")                    # the socket replayed from the old cursor
            return
        # The live server always reports where its ring starts (the ICD says
        # null unless something was evicted), so compare it with our cursor.
        marks = [m for m in (hello.get("min_available_seq"), hello.get("buffer_evicted_before_seq"))
                 if m is not None]
        if marks and max(marks) > last + 1:
            self._skip_evicted(epoch, last, max(marks), "evicted while disconnected",
                               hello.get("current_tick"))

    def _skip_evicted(self, epoch, last, first_available, reason, tick):
        """The ring now starts at `first_available`, past our cursor. With no
        packets stored yet that is just where history begins; otherwise the
        packets in between are gone for good and the gap is recorded."""
        if last > 0:
            self.store.record_gap(epoch, last + 1, first_available - 1, reason)
            self.stats["gaps"] += 1
            self.store.kv_set("resync_needed", {"epoch": epoch, "tick": tick,
                                                "why": "packets %d..%d %s" % (last + 1, first_available - 1, reason)})
            self._log("[ingest] GAP: seq %d..%d lost (%s)" % (last + 1, first_available - 1, reason))
        else:
            self._log("[ingest] history starts at seq %d (earlier packets already evicted)" % first_available)
        self.store.advance_cursor(epoch, first_available - 1)

    def _on_packet(self, pkt):
        epoch, last = self._cursor()
        seq = pkt["seq"]
        if seq <= last:
            self.store.add_packets(epoch, [pkt])            # replayed duplicate: a no-op
            return
        if seq > last + 1 and self.contiguous:
            # Fill the hole before the cursor moves past it, so a crash here loses nothing.
            gaps_before = self.stats["gaps"]
            self.backfill("seq jumped %d -> %d" % (last, seq))
            epoch, _ = self._cursor()
            missing = self.store.count_missing(epoch, last + 1, seq - 1)
            if missing and self.stats["gaps"] == gaps_before:
                # Not evicted, and the server does not have them either.
                self.contiguous = False
                self.store.kv_set("seq_not_contiguous", {"at_seq": seq, "missing": missing})
                self._log("[ingest] seq %d..%d absent on the server too; treating seq as "
                          "non-contiguous from here" % (last + 1, seq - 1))
        self.stats["packets"] += self.store.add_packets(epoch, [pkt])

    def handle_frame(self, text):
        try:
            msg = json.loads(text)
        except ValueError:
            self._log("[ingest] dropped a frame that is not JSON (%d bytes)" % len(text))
            return
        if not isinstance(msg, dict):
            return
        kind = msg.get("kind")
        if kind == "hello":
            self._on_hello(msg)
        elif kind == "stream_lagged":
            self._log("[ingest] server says we lagged (skipped %s)" % msg.get("skipped"))
            self.backfill("stream_lagged")
        elif isinstance(msg.get("seq"), int):
            self._on_packet(msg)
        else:
            self._log("[ingest] ignored control frame kind=%r" % kind)

    # -- connection loop -------------------------------------------------------
    def run_connection(self, deadline=None):
        """One socket, from ticket to loss. Returns True if a hello arrived."""
        self._got_hello = False
        _, last = self._cursor()
        ticket = self.api.ws_ticket()
        url = "%s/ws/company/stream?ticket=%s&after_seq=%d" % (self.ws_base, ticket, last)
        ws = self._connect(url)
        self.stats["connects"] += 1
        got_hello = False
        last_frame = self._clock()
        try:
            while not self.stop and (deadline is None or self._clock() < deadline):
                text = ws.recv(timeout=RECV_POLL_S)
                if text is None:
                    if self._clock() - last_frame > self.silence_limit_s:
                        self._log("[ingest] no frame for %.0f s; reconnecting" % self.silence_limit_s)
                        return got_hello
                    continue
                last_frame = self._clock()
                if not got_hello and '"hello"' in text[:200]:
                    got_hello = self._got_hello = True
                self.handle_frame(text)
                self.store.kv_set("ingestor_heartbeat", {"wall": time.time()})
        finally:
            ws.close()
        return got_hello

    def run(self, seconds=None):
        deadline = None if seconds is None else self._clock() + seconds
        attempt = 0
        while not self.stop and (deadline is None or self._clock() < deadline):
            self._got_hello = False
            try:
                self.run_connection(deadline)
            except WsClosed as err:
                self._log("[ingest] stream closed: %s" % err)
            except (WsError, OSError) as err:
                self._log("[ingest] stream error: %s" % err)
            except Exception as err:                        # HTTP errors from the API client
                if type(err).__name__ != "ApiError":
                    raise
                self._log("[ingest] api error: %s" % err)
            attempt = 1 if self._got_hello else attempt + 1  # a good link resets the backoff
            if self.stop or (deadline is not None and self._clock() >= deadline):
                break
            wait = RECONNECT_BACKOFF_S[min(attempt, len(RECONNECT_BACKOFF_S)) - 1]
            self._sleep(wait)
        return self.stats


def take_snapshot(api, store, mode):
    """One metered cold-recovery pull, stored in kv. Free quota: 2 compact per
    16 ticks, 1 full per 32 ticks, shared by the whole team; beyond that it costs
    hundreds to thousands of dollars per call. Refuses if we pulled recently."""
    tick = api.whoami().get("tick")
    last = store.kv_get("snapshot_tick")
    floor = 16 if mode == "compact" else 32
    if last is not None and tick is not None and tick - last < floor:
        raise SystemExit("Refusing: last snapshot was at tick %s, now %s (need %d ticks apart)."
                         % (last, tick, floor))
    snap = api.telemetry_compact(i_accept_metering=True) if mode == "compact" \
        else api.state_full(i_accept_metering=True)
    store.kv_set("snapshot", snap)
    store.kv_set("snapshot_tick", tick)
    store.kv_set("resync_needed", None)
    return snap


def print_status(store):
    cur = store.cursor()
    print("database:", store.path)
    print("cursor (stream_epoch, last_seq):", cur)
    for k, v in sorted(store.counts().items()):
        print("  %-18s %s" % (k, v))
    pulse = store.latest_pulse()
    if pulse:
        print("latest pulse: tick %s  cash $%s  weather %s  wind %.1f m/s"
              % (pulse["tick"], format(pulse["cash"] or 0, ",.2f"), pulse["clearance"],
                 pulse["wind_shear_ms"] or 0.0))
    for a in store.assemblies():
        print("  assembly %-24s node %-14s fuel %s t  link %s"
              % (a["assembly_id"], a["node_id"], a["fuel_t"], a["link_tier"]))
    need = store.kv_get("resync_needed")
    if need:
        print("resync needed:", need)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Company stream ingestor (read-only, $0).")
    ap.add_argument("--db", default=config.DEFAULT_DB)
    ap.add_argument("--seconds", type=float, default=None, help="stop after this long")
    ap.add_argument("--status", action="store_true", help="print what the database holds and exit")
    ap.add_argument("--snapshot", choices=("compact", "full"), default=None,
                    help="one METERED cold-recovery pull before streaming (see take_snapshot)")
    args = ap.parse_args(argv)
    store = Store(args.db)
    if args.status:
        print_status(store)
        return 0
    import api_client
    url, _ = config.require_env()
    api = api_client.from_env(source="daemon")
    if args.snapshot:
        take_snapshot(api, store, args.snapshot)
        print("[ingest] stored one %s snapshot" % args.snapshot, flush=True)
    ing = Ingestor(api, store, config.ws_url(url))
    try:
        stats = ing.run(args.seconds)
    except KeyboardInterrupt:
        stats = ing.stats
    print("[ingest] stopped:", stats, " cursor:", store.cursor(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
