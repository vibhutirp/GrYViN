"""WebSocket client, SQLite store and stream ingestor, against local doubles.

    python3 -I -m unittest discover -s tests -p 'test_ground_stream.py'
"""
import json
import os
import struct
import tempfile
import threading
import time
import unittest

import ground_helpers as gh
from ground_helpers import FakeApi, FakeWsServer, ScriptedWs, frames, hello, packet, pulse

from ingestor import Ingestor, RECONNECT_BACKOFF_S
from store import KNOWN_KINDS, Store
from ws_client import WsClient, WsClosed, WsError, WsHandshakeError


# ============================== WebSocket client ==============================
class WsClientTests(unittest.TestCase):
    def serve(self, handler, **kw):
        srv = FakeWsServer(handler, **kw)
        self.addCleanup(srv.stop)
        return srv

    def test_handshake_sends_path_query_and_upgrade_headers(self):
        seen = {}

        def handler(conn):
            seen.update(conn.headers)
            conn.send_text("hi")
        srv = self.serve(handler)
        ws = WsClient.connect(srv.url + "/ws/company/stream?ticket=wst-abc&after_seq=41")
        self.assertEqual(ws.recv(timeout=2), "hi")
        ws.close()
        self.assertEqual(srv.paths, ["/ws/company/stream?ticket=wst-abc&after_seq=41"])
        self.assertEqual(seen["upgrade"].lower(), "websocket")
        self.assertEqual(seen["sec-websocket-version"], "13")
        self.assertNotIn("sec-websocket-extensions", seen)       # never offer compression

    def test_text_frames_of_every_length_encoding(self):
        sizes = [0, 1, 125, 126, 300, 65535, 65536, 200000]

        def handler(conn):
            for n in sizes:
                conn.send_text("x" * n)
        srv = self.serve(handler)
        ws = WsClient.connect(srv.url + "/")
        for n in sizes:
            self.assertEqual(len(ws.recv(timeout=5)), n)
        ws.close()

    def test_fragmented_message_is_reassembled(self):
        body = json.dumps({"kind": "event", "seq": 5, "data": {"message": "m" * 5000}})

        def handler(conn):
            conn.send_text(body, pieces=7)
            conn.send_text("after")
        srv = self.serve(handler)
        ws = WsClient.connect(srv.url + "/")
        self.assertEqual(ws.recv(timeout=2), body)
        self.assertEqual(ws.recv(timeout=2), "after")
        ws.close()

    def test_ping_inside_a_fragmented_message_is_answered(self):
        got = {}

        def handler(conn):
            conn.send_raw(conn.frame(0x1, b"first-", fin=False))
            conn.send_raw(conn.frame(0x9, b"are-you-there"))
            conn.send_raw(conn.frame(0x0, b"second", fin=True))
            got["pong"] = conn.read_frame()
        srv = self.serve(handler)
        ws = WsClient.connect(srv.url + "/")
        self.assertEqual(ws.recv(timeout=2), "first-second")
        time.sleep(0.1)
        ws.close()
        op, payload, masked = got["pong"]
        self.assertEqual((op, payload), (0xA, b"are-you-there"))
        self.assertTrue(masked, "client frames must be masked")

    def test_client_text_is_masked_and_readable(self):
        got = {}
        done = threading.Event()

        def handler(conn):
            got["frame"] = conn.read_frame()
            done.set()
        srv = self.serve(handler)
        ws = WsClient.connect(srv.url + "/")
        ws.send_text("hello server")
        self.assertTrue(done.wait(2))
        ws.close()
        self.assertEqual(got["frame"], (0x1, b"hello server", True))

    def test_server_close_raises_with_code_and_reason(self):
        def handler(conn):
            conn.send_raw(conn.frame(0x8, struct.pack(">H", 1008) + b"ticket expired"))
            time.sleep(0.2)
        srv = self.serve(handler)
        ws = WsClient.connect(srv.url + "/")
        with self.assertRaises(WsClosed) as ctx:
            ws.recv(timeout=2)
        self.assertEqual(ctx.exception.code, 1008)
        self.assertIn("ticket expired", ctx.exception.reason)
        with self.assertRaises(WsClosed):
            ws.recv(timeout=0.1)

    def test_dropped_connection_raises_closed(self):
        srv = self.serve(lambda conn: conn.send_text("one"))
        ws = WsClient.connect(srv.url + "/")
        self.assertEqual(ws.recv(timeout=2), "one")
        with self.assertRaises(WsClosed):
            ws.recv(timeout=2)

    def test_timeout_returns_none_and_keeps_a_half_received_frame(self):
        body = "z" * 3000
        release = threading.Event()

        def handler(conn):
            raw = conn.frame(0x1, body.encode())
            conn.send_raw(raw[:1000])
            release.wait(5)
            conn.send_raw(raw[1000:])
            time.sleep(0.2)
        srv = self.serve(handler)
        ws = WsClient.connect(srv.url + "/")
        self.assertIsNone(ws.recv(timeout=0.3))
        release.set()
        self.assertEqual(ws.recv(timeout=2), body)
        ws.close()

    def test_refused_upgrade_reports_status_without_the_ticket(self):
        srv = self.serve(lambda conn: None, status=401)
        with self.assertRaises(WsHandshakeError) as ctx:
            WsClient.connect(srv.url + "/ws/company/stream?ticket=wst-SECRETTICKET")
        self.assertEqual(ctx.exception.status, 401)
        self.assertNotIn("SECRETTICKET", str(ctx.exception))

    def test_wrong_accept_key_is_rejected(self):
        srv = self.serve(lambda conn: conn.send_text("x"), bad_accept=True)
        with self.assertRaises(WsHandshakeError):
            WsClient.connect(srv.url + "/")

    def test_unreachable_host_error_hides_the_query(self):
        srv = self.serve(lambda conn: None)
        port = srv.port
        srv.stop()
        with self.assertRaises(WsError) as ctx:
            WsClient.connect("ws://127.0.0.1:%d/s?ticket=wst-SECRETTICKET" % port, timeout=1)
        self.assertNotIn("SECRETTICKET", str(ctx.exception))

    def test_non_websocket_url_is_refused(self):
        with self.assertRaises(WsError):
            WsClient.connect("https://example.invalid/x")


# ==================================== store ====================================
class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def test_every_documented_packet_kind_has_a_parseable_sample_and_a_table(self):
        table = {"action_receipt": "receipts", "command_queued": "commands_queued",
                 "telemetry_pulse": "pulses", "recon_geoscan": "geoscan_cells",
                 "assay_discovery": "assays", "flight_playback": "flights",
                 "order_fill": "fills", "event": "events", "dm_received": "dms"}
        self.assertEqual(sorted(table), sorted(KNOWN_KINDS))
        samples = [gh.protocol_sample(k) for k in KNOWN_KINDS]
        self.assertEqual(self.store.add_packets(0, samples), 9)
        for kind, name in table.items():
            n = self.store.db.execute("SELECT COUNT(*) FROM %s" % name).fetchone()[0]
            self.assertGreaterEqual(n, 1, "%s sample did not reach table %s" % (kind, name))

    def test_documented_samples_land_in_the_right_columns(self):
        self.store.add_packets(0, [gh.protocol_sample(k) for k in KNOWN_KINDS])
        p = self.store.latest_pulse()
        self.assertEqual((p["tick"], p["cash"], p["clearance"], p["wind_shear_ms"]),
                         (813, 3421850.5, "clear", 11.4))
        f = self.store.latest_flight("asm_starter_lifter_1")
        self.assertEqual((f["outcome"], f["phase"], f["to_node"]), ("success", "ascent", "leo_return"))
        self.assertEqual((f["achieved_periapsis_m"], f["achieved_apoapsis_m"]), (162400.0, 224800.0))
        self.assertEqual(f["propellant_remaining_t"], 28.8)
        r = self.store.receipts_after(0, 0)[0]
        self.assertEqual((r["ok"], r["created_id"]), (1, "tr-9f2a"))
        self.assertIn("leo_return", r["summary"])
        self.assertEqual(self.store.assembly("asm-001")["fuel_t"], 18.25)
        self.assertEqual(self.store.assembly("asm-003")["link_tier"], "occluded_blackout")
        cell = self.store.db.execute("SELECT * FROM geoscan_cells").fetchone()
        self.assertEqual(json.loads(cell["grades"])["water_ice"], 0.062)

    def test_duplicates_change_nothing(self):
        batch = [packet(1), packet(2), pulse(3, 801)]
        self.assertEqual(self.store.add_packets(0, batch), 3)
        self.assertEqual(self.store.add_packets(0, batch), 0)
        self.assertEqual(self.store.add_packets(0, [packet(2, message="different")]), 0)
        self.assertEqual(self.store.counts()["packets"], 3)
        self.assertEqual(self.store.cursor(), (0, 3))

    def test_cursor_is_the_highest_seq_and_never_moves_back(self):
        self.assertIsNone(self.store.cursor())
        self.store.add_packets(0, [packet(5), packet(4)])
        self.assertEqual(self.store.cursor(), (0, 5))
        self.store.add_packets(0, [packet(2)])
        self.assertEqual(self.store.cursor(), (0, 5))

    def test_cursor_and_packets_commit_together(self):
        class Boom(dict):
            def get(self, key, default=None):
                if key == "data":
                    raise RuntimeError("boom")
                return dict.get(self, key, default)
        with self.assertRaises(RuntimeError):
            self.store.add_packets(0, [packet(1), Boom(seq=2, kind="event")])
        self.assertEqual(self.store.counts()["packets"], 0)
        self.assertIsNone(self.store.cursor())

    def test_frames_without_seq_are_not_stored(self):
        self.assertEqual(self.store.add_packets(0, [hello(), {"kind": "stream_lagged"}]), 0)
        self.assertEqual(self.store.counts()["packets"], 0)

    def test_unknown_kind_is_kept_verbatim(self):
        self.store.add_packets(0, [{"seq": 9, "tick": 3, "kind": "brand_new_kind", "data": {"a": [1, 2]}}])
        row = self.store.db.execute("SELECT kind, data FROM packets").fetchone()
        self.assertEqual((row["kind"], json.loads(row["data"])), ("brand_new_kind", {"a": [1, 2]}))

    def test_new_epoch_restarts_the_cursor_and_keeps_old_rows(self):
        self.store.add_packets(0, [packet(1), packet(2)])
        self.store.begin_epoch(1, tick=900, note="restart")
        self.assertEqual(self.store.cursor(), (1, 0))
        self.assertEqual(self.store.add_packets(1, [packet(1)]), 1)
        self.assertEqual(self.store.counts()["packets"], 3)
        self.assertEqual(self.store.counts()["epochs"], 1)

    def test_archive_epoch_frees_the_keys(self):
        self.store.add_packets(0, [packet(1, message="old"), pulse(2, 700)])
        archived = self.store.archive_epoch(0)
        self.assertLess(archived, 0)
        self.store.begin_epoch(0)
        self.assertEqual(self.store.add_packets(0, [packet(1, message="new")]), 1)
        rows = self.store.db.execute("SELECT stream_epoch, data FROM packets WHERE seq = 1 "
                                     "ORDER BY stream_epoch").fetchall()
        self.assertEqual([r["stream_epoch"] for r in rows], [archived, 0])
        self.assertLess(self.store.archive_epoch(0), archived)      # a second archive gets its own id

    def test_count_missing_and_gaps(self):
        self.store.add_packets(0, [packet(1), packet(2), packet(5)])
        self.assertEqual(self.store.count_missing(0, 1, 5), 2)
        self.assertEqual(self.store.count_missing(0, 6, 5), 0)
        self.store.record_gap(0, 3, 4, "test")
        self.store.record_gap(0, 9, 8, "empty range is ignored")
        self.assertEqual(self.store.counts()["gaps"], 1)

    def test_assembly_table_keeps_the_newest_tick(self):
        new = {"assembly_id": "asm_x", "node_id": "leo_return", "fuel_t": 30.0, "in_transit": False}
        old = {"assembly_id": "asm_x", "node_id": "earth_baja", "fuel_t": 520.0, "in_transit": False}
        self.store.add_packets(0, [pulse(2, 811, assemblies=[new])])
        self.store.add_packets(0, [pulse(1, 810, assemblies=[old])])     # late, older
        self.assertEqual(self.store.assembly("asm_x")["node_id"], "leo_return")
        self.assertIsNone(self.store.assembly("nope"))

    def test_events_filter_by_tick_and_severity(self):
        self.store.add_packets(0, [packet(1, tick=10, severity="info", category="a", message="x"),
                                   packet(2, tick=20, severity="warning", category="b", message="y"),
                                   packet(3, tick=30, severity="critical", category="c", message="z")])
        self.assertEqual(len(self.store.events_since(15)), 2)
        self.assertEqual([e["category"] for e in self.store.events_since(0, "warning")], ["b", "c"])

    def test_kv_round_trip(self):
        self.assertEqual(self.store.kv_get("missing", 7), 7)
        self.store.kv_set("k", {"a": 1})
        self.store.kv_set("k", {"a": 2})
        self.assertEqual(self.store.kv_get("k"), {"a": 2})

    def test_action_log_round_trip(self):
        self.store.add_packets(0, [packet(4)])
        acts = [{"kind": "draw_credit", "amount": 1.0}]
        self.store.action_record_sent("key-1", "plan", "step", acts, 812,
                                      {"ok": True, "queued": 1, "deduplicated": False}, True)
        row = self.store.action_get("key-1")
        self.assertEqual((row["cursor_epoch"], row["cursor_seq"], row["queued"]), (0, 4, 1))
        self.assertIsNone(row["receipt_ok"])
        self.store.action_record_receipt("key-1", {"stream_epoch": 0, "seq": 6, "ok": 1, "summary": "done"})
        self.assertEqual(self.store.action_get("key-1")["receipt_summary"], "done")
        self.assertIsNone(self.store.action_get("other"))

    def test_survives_reopen_and_a_second_connection(self):
        path = os.path.join(tempfile.mkdtemp(), "sub", "g.db")
        a = Store(path)
        a.add_packets(3, [packet(1), pulse(2, 801)])
        b = Store(path)                                   # the daemon's connection
        self.assertEqual(b.cursor(), (3, 2))
        a.add_packets(3, [packet(3)])
        self.assertEqual(b.cursor(), (3, 3))
        b.kv_set("from_daemon", 1)
        self.assertEqual(a.kv_get("from_daemon"), 1)
        a.close()
        b.close()
        c = Store(path)
        self.assertEqual(c.counts()["packets"], 3)
        c.close()


# =================================== ingestor ===================================
class IngestorTests(unittest.TestCase):
    def make(self, api=None, scripts=None):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.api = api or FakeApi()
        self.urls, self.sockets, self.sleeps, self.logs = [], [], [], []
        scripts = list(scripts or [])

        def connect(url):
            self.urls.append(url)
            if not scripts:
                self.ing.stop = True
                raise WsError("no more scripted connections")
            item = scripts.pop(0)
            if isinstance(item, Exception):
                raise item
            ws = ScriptedWs(item)
            self.sockets.append(ws)
            return ws

        self.ing = Ingestor(self.api, self.store, "ws://test", connect=connect,
                            sleep=self.sleeps.append, log=self.logs.append)
        return self.ing

    def test_first_boot_starts_at_zero_and_stores_the_replay(self):
        ing = self.make(scripts=[frames(hello(epoch=4, latest=3), packet(1), packet(2), pulse(3, 801))])
        ing.run()
        self.assertTrue(self.urls[0].endswith("/ws/company/stream?ticket=wst-fake-1&after_seq=0"))
        self.assertEqual(self.store.cursor(), (4, 3))
        self.assertEqual(self.store.counts()["packets"], 3)
        self.assertEqual(self.store.kv_get("company_id"), "co-test")
        self.assertTrue(self.sockets[0].closed)

    def test_first_boot_mid_stream_is_not_a_gap(self):
        # What the live server sent on first contact: the ring starts at 2444.
        api = FakeApi(epoch=8, ring=[packet(n) for n in range(2444, 2478)])
        ing = self.make(api, scripts=[frames(hello(epoch=8, latest=2476, min_avail=2444),
                                             *[packet(n) for n in range(2444, 2478)])])
        ing.run()
        self.assertEqual(self.store.cursor(), (8, 2477))
        self.assertEqual(self.store.counts()["packets"], 34)
        self.assertEqual(self.store.counts()["gaps"], 0)
        self.assertIsNone(self.store.kv_get("resync_needed"))
        self.assertEqual(api.stream_calls, [], "nothing to backfill")
        self.assertTrue(ing.contiguous)

    def test_backfill_works_with_and_without_stream_epoch_on_the_page(self):
        for send_epoch in (False, True):
            api = FakeApi(epoch=3, ring=[packet(n) for n in range(1, 6)], send_epoch=send_epoch)
            ing = self.make(api, scripts=[frames(hello(epoch=3, latest=5), packet(1), packet(5))])
            ing.run()
            self.assertEqual(self.store.cursor(), (3, 5), send_epoch)
            self.assertEqual(self.store.count_missing(3, 1, 5), 0, send_epoch)
            self.assertEqual(ing.stats["epoch_resets"], 0, send_epoch)

    def test_backfill_before_any_hello_waits_when_the_page_has_no_epoch(self):
        api = FakeApi(ring=[packet(1)])
        ing = self.make(api)
        self.assertEqual(ing.backfill("cold"), 0)
        self.assertIsNone(self.store.cursor())
        api.send_epoch = True
        self.assertEqual(ing.backfill("cold"), 1)
        self.assertEqual(self.store.cursor(), (0, 1))

    def test_reconnect_resumes_from_the_cursor_with_a_fresh_ticket(self):
        ing = self.make(scripts=[frames(hello(latest=2), packet(1), packet(2)),
                                 frames(hello(latest=4), packet(3), packet(4))])
        ing.run()
        self.assertIn("ticket=wst-fake-1&after_seq=0", self.urls[0])
        self.assertIn("ticket=wst-fake-2&after_seq=2", self.urls[1])
        self.assertEqual(self.store.cursor(), (0, 4))

    def test_replayed_duplicates_are_harmless(self):
        ing = self.make(scripts=[frames(hello(latest=2), packet(1), packet(2)),
                                 frames(hello(latest=3), packet(1), packet(2), packet(3))])
        ing.run()
        self.assertEqual(self.store.counts()["packets"], 3)
        self.assertEqual(self.api.stream_calls, [], "no backfill for a clean replay")

    def test_new_epoch_resets_the_cursor_and_backfills_the_ring(self):
        api = FakeApi(epoch=0)
        ing = self.make(api, scripts=[frames(hello(epoch=0, latest=50), packet(49), packet(50))])
        ing.contiguous = False                       # the first packet is 49: not a gap to chase
        ing.run()
        self.assertEqual(self.store.cursor(), (0, 50))
        # server restarts: new epoch, sequence starts over, ring holds 1..3
        api.epoch, api.ring = 1, [packet(1, message="e1"), packet(2), packet(3)]
        ing2 = Ingestor(api, self.store, "ws://test", log=self.logs.append, sleep=self.sleeps.append,
                        connect=lambda url: self.urls.append(url) or ScriptedWs(
                            frames(hello(epoch=1, latest=3), packet(4, message="live"))))
        with self.assertRaises(WsClosed):
            ing2.run_connection()
        self.assertIn("after_seq=50", self.urls[-1])          # we asked from the old cursor
        self.assertEqual(api.stream_calls[0], 0)              # then recovered from seq 0 over HTTP
        self.assertEqual(self.store.cursor(), (1, 4))
        self.assertEqual(self.store.count_missing(1, 1, 4), 0)
        self.assertEqual(self.store.count_missing(0, 49, 50), 0, "old epoch rows are kept")
        self.assertEqual(self.store.kv_get("resync_needed")["epoch"], 1)
        self.assertEqual(ing2.stats["epoch_resets"], 1)

    def test_same_epoch_with_a_sequence_that_went_backwards_is_a_reset(self):
        api = FakeApi(epoch=0)
        ing = self.make(api, scripts=[frames(hello(latest=3), packet(1, message="before"), packet(2), packet(3))])
        ing.run()
        api.ring = [packet(1, message="after")]
        ing2 = Ingestor(api, self.store, "ws://test", log=self.logs.append,
                        connect=lambda url: ScriptedWs(frames(hello(epoch=0, latest=1))))
        with self.assertRaises(WsClosed):
            ing2.run_connection()
        self.assertEqual(self.store.cursor(), (0, 1))
        rows = self.store.db.execute("SELECT stream_epoch, data FROM packets WHERE seq = 1 "
                                     "ORDER BY stream_epoch DESC").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(json.loads(rows[0]["data"])["message"], "after")
        self.assertLess(rows[1]["stream_epoch"], 0)
        self.assertEqual(json.loads(rows[1]["data"])["message"], "before")

    def test_eviction_reported_by_hello_is_recorded_as_a_gap(self):
        ing = self.make(scripts=[frames(hello(latest=2), packet(1), packet(2)),
                                 frames(hello(latest=300, min_avail=250, evicted=250), packet(250), packet(251))])
        ing.run()
        gap = self.store.db.execute("SELECT from_seq, to_seq FROM gaps").fetchone()
        self.assertEqual((gap["from_seq"], gap["to_seq"]), (3, 249))
        self.assertEqual(self.store.cursor(), (0, 251))
        self.assertTrue(self.store.kv_get("resync_needed"))
        self.assertEqual(self.api.stream_calls, [], "the evicted range is not requested again")

    def test_a_jump_in_seq_is_backfilled_before_the_cursor_moves(self):
        api = FakeApi(ring=[packet(n) for n in range(1, 8)])
        ing = self.make(api, scripts=[frames(hello(latest=2), packet(1), packet(2), packet(6), packet(7))])
        ing.run()
        self.assertEqual(api.stream_calls, [2])
        self.assertEqual(self.store.count_missing(0, 1, 7), 0)
        self.assertEqual(self.store.counts()["gaps"], 0)

    def test_backfill_follows_has_more(self):
        api = FakeApi(ring=[packet(n) for n in range(1, 11)])
        api.page_limit = 3
        ing = self.make(api, scripts=[frames(hello(latest=10), {"kind": "stream_lagged", "skipped": 10,
                                                                  "latest_seq": 10, "min_available_seq": 1})])
        ing.run()
        self.assertEqual(api.stream_calls, [0, 3, 6, 9])
        self.assertEqual(self.store.cursor(), (0, 10))

    def test_backfill_records_what_the_server_already_evicted(self):
        api = FakeApi(ring=[packet(n) for n in range(40, 46)])
        ing = self.make(api, scripts=[frames(hello(latest=2), packet(1), packet(2), packet(45))])
        ing.run()
        gap = self.store.db.execute("SELECT from_seq, to_seq FROM gaps").fetchone()
        self.assertEqual((gap["from_seq"], gap["to_seq"]), (3, 39))
        self.assertEqual(self.store.cursor(), (0, 45))

    def test_holes_the_server_also_lacks_stop_the_backfilling(self):
        api = FakeApi(ring=[packet(1), packet(2), packet(5), packet(9)])
        ing = self.make(api, scripts=[frames(hello(latest=2), packet(1), packet(2), packet(5), packet(9))])
        ing.run()
        self.assertFalse(ing.contiguous)
        self.assertEqual(len(api.stream_calls), 1, "one probe, then seq is treated as non-contiguous")
        self.assertEqual(self.store.cursor(), (0, 9))

    def test_garbage_frames_do_not_stop_the_stream(self):
        ing = self.make(scripts=[["not json", "[1,2]", json.dumps(hello(latest=1)), "{}",
                                  json.dumps({"kind": "mystery"}), json.dumps(packet(1))]])
        ing.run()
        self.assertEqual(self.store.cursor(), (0, 1))

    def test_reconnect_backoff_follows_the_protocol_and_resets_after_success(self):
        fail = WsError("down")
        ing = self.make(scripts=[fail, fail, fail, fail, fail,
                                 frames(hello(latest=1), packet(1)), fail])
        ing.run()
        self.assertEqual(self.sleeps[:5], [0.5, 1.0, 2.0, 5.0, 5.0])
        self.assertEqual(self.sleeps[5], 0.5, "a good connection resets the backoff")
        self.assertEqual(tuple(sorted(set(self.sleeps))), RECONNECT_BACKOFF_S)

    def test_ticket_failure_is_retried_not_fatal(self):
        class ApiError(Exception):
            pass
        api = FakeApi()
        real, calls = api.ws_ticket, []

        def flaky():
            calls.append(1)
            if len(calls) == 1:
                raise ApiError("503")
            return real()
        api.ws_ticket = flaky
        ing = self.make(api, scripts=[frames(hello(latest=1), packet(1))])
        ing.run()
        self.assertEqual(self.store.cursor(), (0, 1))
        self.assertGreaterEqual(len(calls), 2)

    def test_unexpected_exceptions_are_not_swallowed(self):
        api = FakeApi()
        api.ws_ticket = lambda: 1 / 0
        ing = self.make(api, scripts=[[]])
        with self.assertRaises(ZeroDivisionError):
            ing.run()

    def test_a_silent_socket_is_dropped(self):
        now = [0.0]

        def clock():
            now[0] += 10.0
            return now[0]
        self.make(scripts=[])
        ws = ScriptedWs(frames(hello(latest=0)) + [None] * 20)
        ing = Ingestor(self.api, self.store, "ws://test", connect=lambda url: ws, clock=clock,
                       log=self.logs.append, silence_limit_s=45.0)
        self.assertTrue(ing.run_connection())
        self.assertTrue(ws.closed)
        self.assertTrue(any("no frame" in m for m in self.logs))
        self.assertGreater(len(ws.items), 0, "gave up before reading every timeout")

    def test_end_to_end_over_a_real_socket(self):
        sent = [hello(epoch=2, latest=3), packet(1), pulse(2, 801, cash=5.0), packet(3)]

        def handler(conn):
            conn.send_text(json.dumps(sent[0]))
            conn.send_text(json.dumps(sent[1]), pieces=3)
            conn.send_raw(conn.frame(0x9, b"p"))
            conn.send_text(json.dumps(sent[2]))
            conn.send_text(json.dumps(sent[3]))
            conn.send_raw(conn.frame(0x8, struct.pack(">H", 1000)))
            time.sleep(0.2)
        srv = FakeWsServer(handler)
        self.addCleanup(srv.stop)
        store = Store(os.path.join(tempfile.mkdtemp(), "e2e.db"))
        self.addCleanup(store.close)
        api = FakeApi(epoch=2)
        ing = Ingestor(api, store, srv.url, log=lambda m: None)
        with self.assertRaises(WsClosed):
            ing.run_connection()
        self.assertEqual(srv.paths, ["/ws/company/stream?ticket=wst-fake-1&after_seq=0"])
        self.assertEqual(store.cursor(), (2, 3))
        self.assertEqual(store.latest_pulse()["cash"], 5.0)
        self.assertEqual(srv.errors, [])


if __name__ == "__main__":
    unittest.main()
