"""SQLite (WAL) store for the company stream. Stdlib only.

The server keeps 16 ticks of history, so this file is the only durable record
of receipts, flight traces, scans, fills and messages.

  packets            every stream packet, verbatim, keyed (stream_epoch, seq)
  stream_cursor      the single row (stream_epoch, last_seq) to resume from
  typed tables       one per packet kind, filled in the same transaction
  assemblies_latest  newest telemetry row per assembly
  epochs, gaps       epoch transitions and ranges lost to eviction
  actions_sent       what the control daemon sent, by idempotency key

Inserting a packet is idempotent: a replayed or backfilled duplicate changes
nothing. The cursor moves in the same transaction as the packet it covers.
"""
import json
import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS packets (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER,
  kind TEXT NOT NULL, data TEXT NOT NULL, received_at REAL NOT NULL,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS packets_kind_tick ON packets (kind, tick);

CREATE TABLE IF NOT EXISTS stream_cursor (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  stream_epoch INTEGER NOT NULL, last_seq INTEGER NOT NULL, updated_at REAL NOT NULL);

CREATE TABLE IF NOT EXISTS epochs (
  stream_epoch INTEGER PRIMARY KEY, first_seen_at REAL NOT NULL,
  first_tick INTEGER, note TEXT);

CREATE TABLE IF NOT EXISTS gaps (
  id INTEGER PRIMARY KEY AUTOINCREMENT, stream_epoch INTEGER NOT NULL,
  from_seq INTEGER NOT NULL, to_seq INTEGER NOT NULL,
  detected_at REAL NOT NULL, reason TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS pulses (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  cash REAL, credit_debt REAL, clearance TEXT, wind_shear_ms REAL,
  lightning_risk REAL, next_clear_eta_ticks INTEGER,
  in_transit_count INTEGER, command_queue_len INTEGER,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS pulses_tick ON pulses (tick);

CREATE TABLE IF NOT EXISTS assemblies_latest (
  assembly_id TEXT PRIMARY KEY, tick INTEGER NOT NULL, label TEXT, node_id TEXT,
  in_transit INTEGER, link_tier TEXT, health REAL, fuel_t REAL, data TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS receipts (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER,
  ok INTEGER, summary TEXT, created_id TEXT, command_id TEXT, data TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS commands_queued (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER,
  command_id TEXT, target_node TEXT, queued_for_pass_tick INTEGER,
  execute_tick INTEGER, data TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS flights (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER,
  flight_id TEXT, assembly_id TEXT, phase TEXT, outcome TEXT, diagnostic TEXT,
  from_node TEXT, to_node TEXT, achieved_apoapsis_m REAL, achieved_periapsis_m REAL,
  propellant_remaining_t REAL, data TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS events (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER,
  severity TEXT, category TEXT, message TEXT, data TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS events_tick ON events (tick);

CREATE TABLE IF NOT EXISTS fills (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER,
  trade_id TEXT, node_id TEXT, commodity TEXT, buyer_id TEXT, seller_id TEXT,
  price REAL, quantity REAL, data TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS dms (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER,
  msg_id TEXT, sender_id TEXT, topic TEXT, body TEXT, data TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS geoscan_cells (
  body_id TEXT NOT NULL, lat_deg REAL NOT NULL, lon_deg REAL NOT NULL,
  scanned_tick INTEGER NOT NULL, noise_sigma REAL, grades TEXT, data TEXT NOT NULL,
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL,
  PRIMARY KEY (body_id, lat_deg, lon_deg, scanned_tick)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS assays (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER,
  node_id TEXT, survey_level INTEGER, data TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS actions_sent (
  idempotency_key TEXT PRIMARY KEY, plan_id TEXT, step TEXT,
  actions TEXT NOT NULL, sent_at REAL NOT NULL, sent_tick INTEGER,
  cursor_epoch INTEGER, cursor_seq INTEGER,
  http_ok INTEGER, queued INTEGER, deduplicated INTEGER, response TEXT,
  receipt_epoch INTEGER, receipt_seq INTEGER, receipt_ok INTEGER, receipt_summary TEXT);

CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL);
"""

KNOWN_KINDS = ("action_receipt", "command_queued", "telemetry_pulse", "recon_geoscan",
               "assay_discovery", "flight_playback", "order_fill", "event", "dm_received")


def _j(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)


class Store:
    def __init__(self, path, timeout=10.0):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path, timeout=timeout, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    # -- cursor and epochs ---------------------------------------------------
    def cursor(self):
        """(stream_epoch, last_seq), or None before the first packet or hello."""
        row = self.db.execute("SELECT stream_epoch, last_seq FROM stream_cursor WHERE id = 1").fetchone()
        return (row["stream_epoch"], row["last_seq"]) if row else None

    def _set_cursor(self, epoch, seq):
        self.db.execute(
            "INSERT INTO stream_cursor (id, stream_epoch, last_seq, updated_at) VALUES (1, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET stream_epoch = excluded.stream_epoch, "
            "last_seq = excluded.last_seq, updated_at = excluded.updated_at",
            (epoch, seq, time.time()))

    def begin_epoch(self, epoch, tick=None, note=None):
        """Record a new stream epoch and restart the cursor at seq 0."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT OR IGNORE INTO epochs (stream_epoch, first_seen_at, first_tick, note) "
                            "VALUES (?, ?, ?, ?)", (epoch, time.time(), tick, note))
            self._set_cursor(epoch, 0)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    _EPOCH_TABLES = ("packets", "pulses", "receipts", "commands_queued", "flights", "events",
                     "fills", "dms", "assays", "geoscan_cells", "gaps")

    def archive_epoch(self, epoch):
        """Move every row of `epoch` to a fresh negative epoch id and return it.
        For a server that restarts its sequence without changing the epoch
        number: the old packets stay, and their keys no longer collide."""
        low = self.db.execute("SELECT MIN(stream_epoch) FROM packets").fetchone()[0]
        archived = min(low if low is not None else 0, 0) - 1
        self.db.execute("BEGIN IMMEDIATE")
        try:
            for table in self._EPOCH_TABLES:
                self.db.execute("UPDATE %s SET stream_epoch = ? WHERE stream_epoch = ?" % table,
                                (archived, epoch))
            self.db.execute("UPDATE actions_sent SET cursor_epoch = ? WHERE cursor_epoch = ?",
                            (archived, epoch))
            self.db.execute("DELETE FROM epochs WHERE stream_epoch = ?", (epoch,))
            self.db.execute("INSERT INTO epochs (stream_epoch, first_seen_at, note) VALUES (?, ?, ?)",
                            (archived, time.time(), "archived copy of epoch %s" % epoch))
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return archived

    def count_missing(self, epoch, lo, hi):
        """How many seq in lo..hi (inclusive) are not stored."""
        if hi < lo:
            return 0
        have = self.db.execute("SELECT COUNT(*) FROM packets WHERE stream_epoch = ? AND seq BETWEEN ? AND ?",
                               (epoch, lo, hi)).fetchone()[0]
        return (hi - lo + 1) - have

    def record_gap(self, epoch, from_seq, to_seq, reason):
        if to_seq < from_seq:
            return
        self.db.execute("INSERT INTO gaps (stream_epoch, from_seq, to_seq, detected_at, reason) "
                        "VALUES (?, ?, ?, ?, ?)", (epoch, from_seq, to_seq, time.time(), reason))

    def advance_cursor(self, epoch, seq):
        """Move the cursor forward without a packet (after a recorded gap)."""
        cur = self.cursor()
        if cur is None or cur[0] != epoch or seq > cur[1]:
            self._set_cursor(epoch, seq)

    # -- packets -------------------------------------------------------------
    def add_packets(self, epoch, packets):
        """Store packets atomically. Returns how many were new."""
        new = 0
        now = time.time()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            cur = self.cursor()
            top = cur[1] if cur and cur[0] == epoch else 0
            for p in packets:
                seq, kind = p.get("seq"), p.get("kind")
                if not isinstance(seq, int) or not isinstance(kind, str):
                    continue                      # control frames are not stored here
                data = p.get("data")
                done = self.db.execute(
                    "INSERT OR IGNORE INTO packets (stream_epoch, seq, tick, kind, data, received_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (epoch, seq, p.get("tick"), kind, _j(data), now)).rowcount
                if done:
                    new += 1
                    self._index(epoch, seq, p.get("tick"), kind, data if isinstance(data, dict) else {})
                if seq > top:
                    top = seq
            if cur is None or cur[0] != epoch or top > cur[1]:
                self._set_cursor(epoch, top)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return new

    def _index(self, epoch, seq, tick, kind, d):
        x = self.db.execute
        if kind == "telemetry_pulse":
            w = d.get("home_weather") or {}
            x("INSERT OR IGNORE INTO pulses VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (epoch, seq, d.get("tick", tick), d.get("cash"), d.get("credit_debt"),
               w.get("clearance"), w.get("wind_shear_ms"), w.get("lightning_risk"),
               w.get("next_clear_eta_ticks"), d.get("in_transit_count"), d.get("command_queue_len")))
            for a in d.get("assemblies") or []:
                aid = a.get("assembly_id")
                if not aid:
                    continue
                x("INSERT INTO assemblies_latest (assembly_id, tick, label, node_id, in_transit, "
                  "link_tier, health, fuel_t, data) VALUES (?,?,?,?,?,?,?,?,?) "
                  "ON CONFLICT(assembly_id) DO UPDATE SET tick = excluded.tick, label = excluded.label, "
                  "node_id = excluded.node_id, in_transit = excluded.in_transit, "
                  "link_tier = excluded.link_tier, health = excluded.health, fuel_t = excluded.fuel_t, "
                  "data = excluded.data WHERE excluded.tick >= assemblies_latest.tick",
                  (aid, d.get("tick", tick), a.get("label"), a.get("node_id"),
                   None if a.get("in_transit") is None else int(bool(a.get("in_transit"))),
                   a.get("link_tier"), a.get("health"), a.get("fuel_t"), _j(a)))
        elif kind == "action_receipt":
            ok = d.get("ok")
            x("INSERT OR IGNORE INTO receipts VALUES (?,?,?,?,?,?,?,?)",
              (epoch, seq, d.get("tick", tick), None if ok is None else int(bool(ok)),
               d.get("summary"), d.get("created_id"), d.get("command_id"), _j(d)))
        elif kind == "command_queued":
            x("INSERT OR IGNORE INTO commands_queued VALUES (?,?,?,?,?,?,?,?)",
              (epoch, seq, tick, d.get("command_id"), d.get("target_node"),
               d.get("queued_for_pass_tick"), d.get("execute_tick"), _j(d)))
        elif kind == "flight_playback":
            x("INSERT OR IGNORE INTO flights VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (epoch, seq, d.get("tick", tick), d.get("id"), d.get("assembly_id"), d.get("phase"),
               d.get("outcome"), d.get("diagnostic"), d.get("from_node"), d.get("to_node"),
               d.get("achieved_apoapsis_m"), d.get("achieved_periapsis_m"),
               d.get("propellant_remaining_t"), _j(d)))
        elif kind == "event":
            x("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?)",
              (epoch, seq, d.get("tick", tick), d.get("severity"), d.get("category"),
               d.get("message"), _j(d)))
        elif kind == "order_fill":
            x("INSERT OR IGNORE INTO fills VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (epoch, seq, d.get("tick", tick), d.get("id"), d.get("node_id"), d.get("commodity"),
               d.get("buyer_id"), d.get("seller_id"), d.get("price"), d.get("quantity"), _j(d)))
        elif kind == "dm_received":
            x("INSERT OR IGNORE INTO dms VALUES (?,?,?,?,?,?,?,?)",
              (epoch, seq, d.get("tick", tick), d.get("id"), d.get("sender_id"), d.get("topic"),
               d.get("body"), _j(d)))
        elif kind == "recon_geoscan":
            for c in d.get("cells") or []:
                if c.get("lat_deg") is None or c.get("lon_deg") is None:
                    continue
                x("INSERT OR REPLACE INTO geoscan_cells VALUES (?,?,?,?,?,?,?,?,?)",
                  (c.get("body_id", d.get("body_id")), c["lat_deg"], c["lon_deg"],
                   c.get("scanned_tick", tick or 0), c.get("noise_sigma"),
                   _j(c.get("grades")), _j(c), epoch, seq))
        elif kind == "assay_discovery":
            x("INSERT OR IGNORE INTO assays VALUES (?,?,?,?,?,?)",
              (epoch, seq, tick, d.get("node_id"), d.get("survey_level"), _j(d)))
        # unknown kinds stay in `packets`, verbatim

    # -- reads for the daemon and for people ----------------------------------
    def latest_pulse(self):
        row = self.db.execute("SELECT * FROM pulses ORDER BY stream_epoch DESC, seq DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def assembly(self, assembly_id):
        row = self.db.execute("SELECT * FROM assemblies_latest WHERE assembly_id = ?",
                              (assembly_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out["data"] = json.loads(out["data"])
        return out

    def assemblies(self):
        return [dict(r) for r in self.db.execute(
            "SELECT assembly_id, tick, label, node_id, in_transit, link_tier, health, fuel_t "
            "FROM assemblies_latest ORDER BY assembly_id")]

    def receipts_after(self, epoch, seq, limit=50):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM receipts WHERE stream_epoch = ? AND seq > ? ORDER BY seq LIMIT ?",
            (epoch, seq, limit))]

    def events_since(self, tick, min_severity=None):
        rows = [dict(r) for r in self.db.execute(
            "SELECT * FROM events WHERE tick >= ? ORDER BY stream_epoch, seq", (tick,))]
        if min_severity:
            order = {"info": 0, "notice": 1, "warning": 2, "error": 3, "critical": 4}
            floor = order.get(min_severity, 0)
            rows = [r for r in rows if order.get(r.get("severity") or "info", 0) >= floor]
        return rows

    def latest_flight(self, assembly_id=None):
        if assembly_id:
            row = self.db.execute("SELECT * FROM flights WHERE assembly_id = ? "
                                  "ORDER BY stream_epoch DESC, seq DESC LIMIT 1", (assembly_id,)).fetchone()
        else:
            row = self.db.execute("SELECT * FROM flights ORDER BY stream_epoch DESC, seq DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def counts(self):
        out = {"packets": self.db.execute("SELECT COUNT(*) FROM packets").fetchone()[0]}
        for r in self.db.execute("SELECT kind, COUNT(*) AS n FROM packets GROUP BY kind"):
            out[r["kind"]] = r["n"]
        out["gaps"] = self.db.execute("SELECT COUNT(*) FROM gaps").fetchone()[0]
        out["epochs"] = self.db.execute("SELECT COUNT(*) FROM epochs").fetchone()[0]
        return out

    # -- daemon action log -----------------------------------------------------
    def action_get(self, key):
        row = self.db.execute("SELECT * FROM actions_sent WHERE idempotency_key = ?", (key,)).fetchone()
        return dict(row) if row else None

    def action_record_sent(self, key, plan_id, step, actions, sent_tick, response, http_ok):
        cur = self.cursor() or (None, None)
        self.db.execute(
            "INSERT INTO actions_sent (idempotency_key, plan_id, step, actions, sent_at, sent_tick, "
            "cursor_epoch, cursor_seq, http_ok, queued, deduplicated, response) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(idempotency_key) DO UPDATE SET "
            "http_ok = excluded.http_ok, queued = excluded.queued, "
            "deduplicated = excluded.deduplicated, response = excluded.response",
            (key, plan_id, step, _j(actions), time.time(), sent_tick, cur[0], cur[1],
             int(bool(http_ok)),
             (response or {}).get("queued") if isinstance(response, dict) else None,
             int(bool((response or {}).get("deduplicated"))) if isinstance(response, dict) else None,
             _j(response)))

    def action_record_receipt(self, key, receipt):
        self.db.execute(
            "UPDATE actions_sent SET receipt_epoch = ?, receipt_seq = ?, receipt_ok = ?, "
            "receipt_summary = ? WHERE idempotency_key = ?",
            (receipt["stream_epoch"], receipt["seq"], receipt["ok"], receipt["summary"], key))

    # -- misc ------------------------------------------------------------------
    def kv_set(self, key, value):
        self.db.execute("INSERT INTO kv (key, value, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
                        "updated_at = excluded.updated_at", (key, _j(value), time.time()))

    def kv_get(self, key, default=None):
        row = self.db.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default
