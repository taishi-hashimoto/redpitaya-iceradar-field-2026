#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from os.path import expanduser
import threading
import time
import struct
import sqlite3
import hashlib
from datetime import datetime, timedelta, timezone
import zmq
import yaml
import numpy as np
import math
from argparse import ArgumentParser
from ..gethostip import get_host_ip

# ---- ヘッダ：decimation, size, base_clock を含む ----
HEADER_FMT  = "<IIfiqqibbb5xfff"
HEADER_SIZE = struct.calcsize(HEADER_FMT)

# 物理定数など
C_M_S     = 299_792_458.0
EPS       = 1e-12
SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS packets (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  sha256           TEXT    NOT NULL UNIQUE,
  recv_ts          TEXT    NOT NULL,
  unix_ts          REAL    NOT NULL,
  size             INTEGER NOT NULL,
  decimation       INTEGER NOT NULL,
  base_clock       REAL    NOT NULL,
  timestamp        INTEGER NOT NULL,
  microsec         INTEGER NOT NULL,
  gnss_timestamp   INTEGER NOT NULL,
  gnss_microsec    INTEGER NOT NULL,
  gnss_fix         INTEGER NOT NULL,
  gnss_siv         INTEGER NOT NULL,
  gnss_siu         INTEGER NOT NULL,
  gnss_lat         REAL    NOT NULL,
  gnss_lon         REAL    NOT NULL,
  gnss_alt         REAL    NOT NULL,
  dt_us            REAL    NOT NULL,
  window_us        REAL    NOT NULL,
  range_max_m      REAL    NOT NULL,
  ch1              BLOB    NOT NULL,
  ch2              BLOB    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_packets_unix_ts ON packets(unix_ts);

-- 表示用の展開だけを格納（NULL許可）
CREATE TABLE IF NOT EXISTS samples (
  packet_id  INTEGER NOT NULL,
  ch         INTEGER NOT NULL,  -- 1 or 2
  i          INTEGER NOT NULL,  -- 0..size-1 (一部だけ保存することもある)
  val        REAL,              -- NaN/InfはNULLで保存
  PRIMARY KEY (packet_id, ch, i),
  FOREIGN KEY (packet_id) REFERENCES packets(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_samples_packet ON samples(packet_id);
"""

class PullToSqliteWithAck(threading.Thread):
    def __init__(self,
                 conf: dict = {},
                 host: str = None,
                 rcv_hwm: int = 20000,
                 snd_hwm: int = 20000,
                 poll_timeout_ms: int = 200,
                 expand_limit: int | None = None):
        super().__init__(daemon=True)
        db_path = expanduser(conf.get("filerecv", {}).get("database", "~/.rpir/data.sqlite3"))
        if host is None:
            host = get_host_ip(conf["radarcontrol"].get("hosts", []))
        pull_port = conf.get("filerecv", {}).get("raw_port", 5184)
        ack_port  = conf.get("filerecv", {}).get("ack_port", 5185)
        protocol  = conf.get("filerecv", {}).get("protocol", "tcp")
        pull_mq = f"{protocol}://{host}:{pull_port}"
        ack_mq = f"{protocol}://{host}:{ack_port}"
        self.db_path = db_path
        self.pull_mq = pull_mq
        self.ack_mq  = ack_mq
        self.rcv_hwm = int(rcv_hwm)
        self.snd_hwm = int(snd_hwm)
        self.poll_timeout_ms = int(poll_timeout_ms)
        self.expand_limit = expand_limit

        self._stop_evt = threading.Event()
        self.ctx = None
        self.pull: zmq.Socket = None
        self.ack: zmq.Socket  = None
        self.con  = None
        # logger
        self.log_interval_s = 5
        self._stat = {"pkts": 0, "samp": 0, "bytes": 0, "acks": 0, "ack_fail": 0, "proc_ms_acc": 0.0}
        self._log_prev = time.monotonic()
        
        # For radarcontrol
        self.fwd_pub: zmq.Socket = None
        self._pub_interval = timedelta(**conf.get("filerecv", {}).get("interval", {"seconds": 2})).total_seconds()
        self._last_pub = 0.0
        # For quicklook
        self._expand_interval = timedelta(**conf.get("filerecv", {}).get("expand_interval", {"seconds": int(self._pub_interval or 2)})).total_seconds()
        self._last_expand = 0.0
        self.expand_limit = expand_limit
        self._fwd_endpoint = conf.get("filerecv", {}).get("mq", "ipc:///tmp/rpir-file")

    def _maybe_log(self):
        now = time.monotonic()
        dt = now - self._log_prev
        if dt < self.log_interval_s:
            return
        pps = self._stat["pkts"] / dt if dt > 0 else 0.0
        sps = self._stat["samp"] / dt if dt > 0 else 0.0
        mbps = (self._stat["bytes"] * 8) / dt / 1e6 if dt > 0 else 0.0
        avg_ms = self._stat["proc_ms_acc"] / self._stat["pkts"] if self._stat["pkts"] else 0.0
        # 1行だけ
        ts = datetime.utcnow().strftime("%H:%M:%S")
        print(f"[filerecv] {ts} pkts={self._stat['pkts']} ({pps:.1f}/s) "
            f"samples={self._stat['samp']:,} ({sps:,.0f}/s) "
            f"in={mbps:.2f} Mb/s ack={self._stat['acks']}/{self._stat['pkts']} "
            f"avg_proc={avg_ms:.1f} ms", flush=True)
        # リセット
        self._stat = {"pkts": 0, "samp": 0, "bytes": 0, "acks": 0, "ack_fail": 0, "proc_ms_acc": 0.0}
        self._log_prev = now

    # ---- DBユーティリティ ----
    @staticmethod
    def _utcnow_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _open_db(path: str) -> sqlite3.Connection:
        con = sqlite3.connect(path, timeout=60, isolation_level=None)
        con.execute("PRAGMA foreign_keys=ON;")
        for stmt in SCHEMA.strip().split(";"):
            s = stmt.strip()
            if s:
                con.execute(s)
        return con

    # ---- パケット処理 ----
    @staticmethod
    def _parse_packet(raw: bytes):
        if len(raw) < HEADER_SIZE:
            raise ValueError(f"packet too short: {len(raw)} < {HEADER_SIZE}")

        (decimation, size, base_clock,
         microsec, timestamp,
         gnss_ts, gnss_us,
         gnss_fix, gnss_siv, gnss_siu,
         gnss_lat, gnss_lon, gnss_alt) = struct.unpack_from(HEADER_FMT, raw, 0)

        nbytes = size * 8
        off1 = HEADER_SIZE
        off2 = off1 + nbytes
        off3 = off2 + nbytes
        if len(raw) < off3:
            raise ValueError(f"packet payload incomplete: need {off3}, got {len(raw)}")

        ch1_blob = memoryview(raw)[off1:off2]
        ch2_blob = memoryview(raw)[off2:off3]
        ch1 = np.frombuffer(ch1_blob, dtype="<f8", count=size, offset=0)
        ch2 = np.frombuffer(ch2_blob, dtype="<f8", count=size, offset=0)

        unix_ts = float(timestamp) + float(microsec) * 1e-6
        header = {
            "decimation": int(decimation),
            "size": int(size),
            "base_clock": float(base_clock),
            "timestamp": int(timestamp),
            "microsec": int(microsec),
            "unix_ts": float(unix_ts),
            "gnss_timestamp": int(gnss_ts),
            "gnss_microsec": int(gnss_us),
            "gnss_fix": int(gnss_fix),
            "gnss_siv": int(gnss_siv),
            "gnss_siu": int(gnss_siu),
            "gnss_lat": float(gnss_lat),
            "gnss_lon": float(gnss_lon),
            "gnss_alt": float(gnss_alt),
        }
        return header, ch1, ch2, ch1_blob, ch2_blob

    @staticmethod
    def _parse_packet_views(raw: bytes):
        if len(raw) < HEADER_SIZE:
            raise ValueError(f"packet too short: {len(raw)} < {HEADER_SIZE}")
        (decimation, size, base_clock,
        microsec, timestamp,
        gnss_ts, gnss_us,
        gnss_fix, gnss_siv, gnss_siu,
        gnss_lat, gnss_lon, gnss_alt) = struct.unpack_from(HEADER_FMT, raw, 0)

        nbytes = size * 8
        off1 = HEADER_SIZE
        off2 = off1 + nbytes
        off3 = off2 + nbytes
        if len(raw) < off3:
            raise ValueError(f"packet payload incomplete: need {off3}, got {len(raw)}")

        ch1_blob = memoryview(raw)[off1:off2]
        ch2_blob = memoryview(raw)[off2:off3]

        unix_ts = float(timestamp) + float(microsec) * 1e-6
        header = {
            "decimation": int(decimation),
            "size": int(size),
            "base_clock": float(base_clock),
            "timestamp": int(timestamp),
            "microsec": int(microsec),
            "unix_ts": float(unix_ts),
            "gnss_timestamp": int(gnss_ts),
            "gnss_microsec": int(gnss_us),
            "gnss_fix": int(gnss_fix),
            "gnss_siv": int(gnss_siv),
            "gnss_siu": int(gnss_siu),
            "gnss_lat": float(gnss_lat),
            "gnss_lon": float(gnss_lon),
            "gnss_alt": float(gnss_alt),
        }
        return header, ch1_blob, ch2_blob

    @staticmethod
    def _compute_fast_time_params(size: int, decimation: int, base_clock: float):
        dec = max(1, int(decimation))
        fs = (base_clock * 1e6) / dec
        dt_us = 1e6 / max(EPS, fs)
        window_us = dt_us * max(1, int(size))
        range_max_m = (window_us * 1e-6) * C_M_S / 2.0 / 1.78  # square root of refractive index of ice √3.17 ~ 1.78
        return dt_us, window_us, range_max_m

    @staticmethod
    def _sanitize(v: float):
        """非有限値は None（= NULL）を返す。"""
        return float(v) if math.isfinite(float(v)) else None

    def _insert_raw_and_maybe_expand(self, raw: bytes, do_expand: bool) -> tuple[str, int]:
        """
        常に raw(BLOB) は保存。do_expand=True の回だけ samples を軽展開。
        戻り値: (sha_hex, expanded_count_per_channel)  ※展開しない回は0
        """
        sha_hex = hashlib.sha256(raw).hexdigest()
        expanded_n = 0
        try:
            header, ch1_blob, ch2_blob = self._parse_packet_views(raw)
            dt_us, window_us, range_max_m = self._compute_fast_time_params(
                header["size"], header["decimation"], header["base_clock"]
            )
            recv_ts = self._utcnow_iso()

            # --- BLOBは毎回保存 ---
            self.con.execute(
                """INSERT OR IGNORE INTO packets
                (sha256, recv_ts, unix_ts,
                    size, decimation, base_clock,
                    timestamp, microsec,
                    gnss_timestamp, gnss_microsec, gnss_fix, gnss_siv, gnss_siu,
                    gnss_lat, gnss_lon, gnss_alt,
                    dt_us, window_us, range_max_m,
                    ch1, ch2)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    sha_hex, recv_ts, header["unix_ts"],
                    header["size"], header["decimation"], header["base_clock"],
                    header["timestamp"], header["microsec"],
                    header["gnss_timestamp"], header["gnss_microsec"],
                    header["gnss_fix"], header["gnss_siv"], header["gnss_siu"],
                    header["gnss_lat"], header["gnss_lon"], header["gnss_alt"],
                    float(dt_us), float(window_us), float(range_max_m),
                    sqlite3.Binary(ch1_blob), sqlite3.Binary(ch2_blob),
                )
            )
            row = self.con.execute("SELECT id FROM packets WHERE sha256=?", (sha_hex,)).fetchone()
            if not row:
                return sha_hex, 0
            packet_id = int(row[0])

            # --- 表示用の軽展開は間引き ---
            if do_expand:
                size = header["size"]
                lim = size if self.expand_limit is None else min(size, int(self.expand_limit))
                # NumPy配列は展開する回だけ作成
                ch1 = np.frombuffer(ch1_blob, dtype="<f8", count=size, offset=0)
                ch2 = np.frombuffer(ch2_blob, dtype="<f8", count=size, offset=0)

                self.con.execute("BEGIN IMMEDIATE")
                try:
                    data1 = [(packet_id, 1, i, self._sanitize(ch1[i])) for i in range(lim)]
                    data2 = [(packet_id, 2, i, self._sanitize(ch2[i])) for i in range(lim)]
                    self.con.executemany(
                        "INSERT OR REPLACE INTO samples(packet_id,ch,i,val) VALUES (?,?,?,?)",
                        data1
                    )
                    self.con.executemany(
                        "INSERT OR REPLACE INTO samples(packet_id,ch,i,val) VALUES (?,?,?,?)",
                        data2
                    )
                    self.con.execute("COMMIT")
                    expanded_n = lim
                except Exception:
                    self.con.execute("ROLLBACK")
                    raise

        except Exception:
            import traceback
            traceback.print_exc()

        return sha_hex, expanded_n

    def packet_ts(self, raw: bytes) -> float:
        decimation, size, _reserved, microsec, timestamp, \
        gnss_timestamp, gnss_microsec, gnss_fix, \
        _siv, _siu, *_rest = struct.unpack_from(HEADER_FMT, raw)
        t = timestamp + microsec * 1e-6
        if gnss_fix != 0:
            t = gnss_timestamp + gnss_microsec * 1e-6
        return t

    # ---- スレッド本体 ----
    def run(self):
        self.ctx = zmq.Context.instance()

        self.pull = self.ctx.socket(zmq.PULL)
        self.pull.setsockopt(zmq.RCVHWM, self.rcv_hwm)
        self.pull.setsockopt(zmq.LINGER, 0)
        self.pull.connect(self.pull_mq)

        self.ack = self.ctx.socket(zmq.PUSH)
        self.ack.setsockopt(zmq.SNDHWM, self.snd_hwm)
        self.ack.setsockopt(zmq.LINGER, 0)
        self.ack.connect(self.ack_mq)

        if self._fwd_endpoint:
            self.fwd_pub = self.ctx.socket(zmq.PUB)
            self.fwd_pub.setsockopt(zmq.LINGER, 0)           # 終了で待たない
            self.fwd_pub.setsockopt(zmq.IMMEDIATE, 1)        # 未接続なら送らない（キューに溜めない）
            self.fwd_pub.setsockopt(zmq.SNDHWM, 10)          # キュー最小
            self.fwd_pub.setsockopt(zmq.SNDTIMEO, 1)         # 1ms で諦める
            self.fwd_pub.bind(self._fwd_endpoint)

        self.con = self._open_db(self.db_path)

        poller = zmq.Poller()
        poller.register(self.pull, zmq.POLLIN)
        best_raw = None
        best_ts  = None

        next_tick = time.monotonic() + self._pub_interval

        try:
            while not self._stop_evt.is_set():
                events = dict(poller.poll(self.poll_timeout_ms))
                if events.get(self.pull) == zmq.POLLIN:
                    raw = self.pull.recv(flags=0)
                    now = time.monotonic()
                    ts = self.packet_ts(raw)
                    if (best_ts is None) or (ts > best_ts):
                        best_ts, best_raw = ts, raw

                    do_pub    = self.fwd_pub is not None
                    do_expand = (self._expand_interval <= 0 or (now - self._last_expand) >= (self._expand_interval - 1e-9))

                    if do_pub:
                        if now >= next_tick:
                            if best_raw is not None:
                                if (self._last_pub is None) or (best_ts > self._last_pub):
                                    try:
                                        self.fwd_pub.send(best_raw, flags=zmq.NOBLOCK)
                                        print(f"[filerecv] forwarded packet last_pub={datetime.fromtimestamp(self._last_pub)} ts={datetime.fromtimestamp(best_ts)}")
                                        self._last_pub = best_ts
                                    except zmq.Again:
                                        pass
                            best_raw = None
                            best_ts  = None
                            next_tick += self._pub_interval
                            if next_tick < now - 1.0:
                                next_tick = now + self._pub_interval

                    t0 = time.monotonic()

                    # BLOBは常に保存、展開は間引き
                    sha_hex, expanded_n = self._insert_raw_and_maybe_expand(raw, do_expand=do_expand)
                    if do_expand:
                        self._last_expand = now

                    proc_ms = (time.monotonic() - t0) * 1000.0

                    # ack は常に返す（shaでOK）
                    ack_ok = False
                    try:
                        self.ack.send_string(sha_hex, flags=zmq.NOBLOCK)
                        ack_ok = True
                    except zmq.Again:
                        pass

                    # 統計（samplesは展開したときだけ加算。2chぶん）
                    self._stat["pkts"] += 1
                    self._stat["samp"] += expanded_n * 2
                    self._stat["bytes"] += len(raw)
                    self._stat["proc_ms_acc"] += proc_ms
                    if ack_ok:
                        self._stat["acks"] += 1
                    else:
                        self._stat["ack_fail"] += 1

                    self._maybe_log()

                else:
                    time.sleep(0.1)
        finally:
            try:
                if self.pull is not None:
                    self.pull.close(0)
                if self.ack is not None:
                    self.ack.close(0)
                if self.fwd_pub is not None:
                    self.fwd_pub.close(0)
            finally:
                if self.con is not None:
                    self.con.close()

    def stop(self):
        self._stop_evt.set()


def main():
    argp = ArgumentParser(description="rpir-filerecv")
    argp.add_argument("--host", type=str, default=None,
                      help="Host/IP to connect (default: auto-detect)")
    argp.add_argument("--conf", type=str, default=expanduser("~/.rpir/config/rpir.yaml"),
                      help="Configuration file (default: %(default)s)")
    args = argp.parse_args()

    conf = yaml.safe_load(open(args.conf, "r", encoding="utf-8")) if args.conf else {}
    t = PullToSqliteWithAck(conf, host=args.host, expand_limit=None)
    t.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        t.stop()
        t.join()


if __name__ == "__main__":
    main()
