#!/usr/bin/env python3

"""
Filewriter process (DB-backed + async PUSH forwarder).

機能概要
- メインスレッド:
  * zeromq PULL で信号処理済みの積分データを受信（元コード同様に非ブロッキング）
  * 受信時刻とともに、生バイト列(raw)を SQLite に BLOB のまま格納
  * サブスレッドへ新着レコードIDを通知（Queue）

- サブスレッド(sender):
  * conf["filewriter"]["mq"] に対して zeromq PUSH ソケットを bind
  * 通知を受けたら、そのレコードの raw を「受信時と同一バイト列のまま」送信
  * アイドル時には DB の未送信(or 未ACK)レコードを新しい順に追加送信（受信を妨げない頻度で）
  * conf["filewriter"]["ack_mq"] があれば、ACK リスナースレッドを立ち上げ、SHA256一致で ack_ts を更新
  * retention_sec 経過した ACK 済みレコードを定期削除

注意
- PUSH は配達保証がないため、厳密な「確認済み」は ACK を構成しない限り不可能です。
  このため ACK を使わない場合は、送信済みマークは付けますが削除は行いません（保持継続）。
- ACK 方式（任意）:
  送信側は「raw を一切改変せず」送出します。サーバ側で受信 raw の SHA256 を計算し,
  その16進文字列だけを `ack_mq`（PUSH→PULL）へ返してください。本プロセスはそれを受けて ack_ts を更新します。
"""

import sys
import time
import struct
import math
import uuid
import sqlite3
import threading
import queue
import hashlib
from os.path import expanduser
import zmq
import yaml
from datetime import datetime, timedelta, timezone
import numpy as np

from rpir.led import LED

CLEANUP_INTERVAL_SEC = 10

SCHEMA = """
PRAGMA wal_autocheckpoint=1000;
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
CREATE TABLE IF NOT EXISTS packets (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  uuid     TEXT    NOT NULL UNIQUE,
  recv_ts  TEXT    NOT NULL,       -- ISO8601 (UTC)
  raw      BLOB    NOT NULL,
  sha256   TEXT    NOT NULL UNIQUE,
  sent_ts  TEXT,                    -- 初回送信時刻(UTC)
  ack_ts   TEXT                     -- ACK受領時刻(UTC)
);
CREATE INDEX IF NOT EXISTS idx_packets_recv_ts  ON packets(recv_ts);
CREATE INDEX IF NOT EXISTS idx_packets_sent_ts ON packets(sent_ts);
CREATE INDEX IF NOT EXISTS idx_packets_ack_ts  ON packets(ack_ts);
"""

def utcnow_iso():
    return datetime.now(timezone.utc).isoformat()

def open_db(db_path):
    con = sqlite3.connect(db_path, timeout=30, isolation_level=None)
    con.execute("PRAGMA foreign_keys=ON;")
    for stmt in SCHEMA.strip().split(";"):
        s = stmt.strip()
        if s:
            con.execute(s)
    return con

def insert_packet(con, raw_bytes):
    h = hashlib.sha256(raw_bytes).hexdigest()
    u = str(uuid.uuid4())
    ts = utcnow_iso()
    cur = con.execute(
        "INSERT OR IGNORE INTO packets(uuid, recv_ts, raw, sha256) VALUES (?, ?, ?, ?)",
        (u, ts, sqlite3.Binary(raw_bytes), h),
    )
    if cur.rowcount == 0:
        row = con.execute("SELECT id FROM packets WHERE sha256=?", (h,)).fetchone()
        return int(row[0])
    return int(con.execute("SELECT last_insert_rowid()").fetchone()[0])

def mark_sent(con, rowid):
    ts = utcnow_iso()
    con.execute("UPDATE packets SET sent_ts = COALESCE(sent_ts, ?) WHERE id= ?", (ts, rowid))

def mark_acked_by_sha(con, sha_hex):
    ts = utcnow_iso()
    con.execute("UPDATE packets SET ack_ts=? WHERE sha256=? AND ack_ts IS NULL", (ts, sha_hex))

def fetch_unsent_batch(con, need_ack, limit=100):
    if need_ack:
        sql = """
        SELECT id, raw FROM packets
        WHERE ack_ts IS NULL
        ORDER BY recv_ts DESC
        LIMIT ?
        """
    else:
        sql = """
        SELECT id, raw FROM packets
        WHERE sent_ts IS NULL
        ORDER BY recv_ts DESC
        LIMIT ?
        """
    return con.execute(sql, (limit,)).fetchall()

def delete_expired_acked(con, older_than_dt, chunk=1000):
    iso = older_than_dt.isoformat()
    ids = con.execute(
        "SELECT id FROM packets WHERE ack_ts IS NOT NULL AND ack_ts < ? LIMIT ?",
        (iso, chunk)
    ).fetchall()
    if not ids:
        return 0
    con.executemany("DELETE FROM packets WHERE id=?", ids)
    return len(ids)

class SenderThread(threading.Thread):
    def __init__(self, conf, db_path, notify_q, led, led_status):
        super().__init__(daemon=True)
        self.conf = conf
        self.db_path = db_path
        self.notify_q = notify_q
        self.led = led
        self.led_status = led_status
        self.ctx = zmq.Context.instance()
        self.stop_event = threading.Event()

        self.need_ack = bool(self.conf["filewriter"].get("ack_mq"))
        self.retention_sec = timedelta(**self.conf["filewriter"].get("retention", {"seconds": 0} if not self.need_ack else {"seconds": 7*24*3600})).total_seconds()

        self.con = None
        self.push = None

        self.ack_thread = None
        if self.need_ack:
            self.ack_thread = AckThread(self.conf, self.db_path)
            self.ack_thread.start()

        self._next_cleanup = time.time() + CLEANUP_INTERVAL_SEC

    def run(self):
        backoff_idle = 0.1
        batch_limit = int(self.conf["filewriter"].get("resend_batch", 100))

        self.push = self.ctx.socket(zmq.PUSH)
        self.push.setsockopt(zmq.SNDHWM, int(self.conf["filewriter"].get("snd_hwm", 10000)))
        self.push.setsockopt(zmq.LINGER, 0)
        self.push.setsockopt(zmq.SNDTIMEO, int(self.conf["filewriter"].get("snd_timeo_ms", 10)))
        self.push.bind(self.conf["filewriter"]["mq"])

        self.con = open_db(self.db_path)

        while not self.stop_event.is_set():
            drained = 0
            while drained < 100:
                try:
                    rowid = self.notify_q.get_nowait()
                    self.notify_q.task_done()
                except queue.Empty:
                    break
                self._send_one_rowid(rowid)
                drained += 1

            batch = fetch_unsent_batch(self.con, need_ack=self.need_ack, limit=batch_limit)
            for rowid, raw in batch:
                if self.stop_event.is_set():
                    break
                self._send_raw(rowid, raw)

            now = time.time()
            if self.retention_sec > 0 and now >= self._next_cleanup:
                cutoff = datetime.now(timezone.utc) - timedelta(seconds=self.retention_sec)
                print(f"filewriter: deleting acked packets older than {cutoff.isoformat()}")
                deleted = delete_expired_acked(self.con, cutoff)
                print(f"filewriter: deleted {deleted} acked packets")
                self._next_cleanup = now + CLEANUP_INTERVAL_SEC

            time.sleep(backoff_idle)

        try:
            if self.push is not None:
                self.push.close(0)
        finally:
            if self.con is not None:
                self.con.close()

    def _send_one_rowid(self, rowid):
        row = self.con.execute("SELECT raw FROM packets WHERE id= ?", (rowid,)).fetchone()
        if not row:
            return
        raw = row[0]
        self._send_raw(rowid, raw)

    def _send_raw(self, rowid, raw):
        try:
            self.push.send(raw, flags=0)
            mark_sent(self.con, rowid)
            self.led.on(self.led_status)
        except zmq.Again:
            pass
        except Exception:
            import traceback
            traceback.print_exc()

    def stop(self):
        self.stop_event.set()
        if self.ack_thread:
            self.ack_thread.stop()
            self.ack_thread.join(timeout=1.0)

class AckThread(threading.Thread):
    """
    サーバが送る ACK を待ち受けて、sha256 一致のレコードに ack_ts を記録
    - conf["filewriter"]["ack_mq"] に PULL で connect（サーバ側は PUSH）
    - 受信ペイロードは ASCII の16進 SHA256 文字列（改行付きでもOK）
    """
    def __init__(self, conf, db_path):
        super().__init__(daemon=True)
        self.conf = conf
        self.db_path = db_path
        self.ctx = zmq.Context.instance()
        self.stop_event = threading.Event()
        self.pull = None
        self.con = None

    def run(self):
        self.pull = self.ctx.socket(zmq.PULL)
        self.pull.setsockopt(zmq.RCVHWM, int(self.conf["filewriter"].get("rcv_hwm", 10000)))
        self.pull.setsockopt(zmq.LINGER, 0)
        self.pull.bind(self.conf["filewriter"]["ack_mq"])
        self.con = open_db(self.db_path)

        poller = zmq.Poller()
        poller.register(self.pull, zmq.POLLIN)
        while not self.stop_event.is_set():
            events = dict(poller.poll(timeout=200))
            if events.get(self.pull) == zmq.POLLIN:
                try:
                    msg = self.pull.recv(flags=0)
                    sha_hex = msg.strip().decode("ascii", errors="ignore").lower()
                    if len(sha_hex) == 64 and all(c in "0123456789abcdef" for c in sha_hex):
                        mark_acked_by_sha(self.con, sha_hex)
                except Exception:
                    import traceback
                    traceback.print_exc()

    def stop(self):
        self.stop_event.set()
        try:
            if self.pull is not None:
                self.pull.close(0)
        finally:
            if self.con is not None:
                self.con.close()

def main():
    if len(sys.argv) == 1:
        path = expanduser("~/.rpir/config/rpir.yaml")
    else:
        path = sys.argv[1]
    conf = yaml.safe_load(open(path, "r", encoding="utf-8"))

    led = LED(conf)
    led_status = conf["led"]["filewriter"]["status"]
    led_error  = conf["led"]["filewriter"]["error"]

    ctx = zmq.Context.instance()
    pull: zmq.Socket = ctx.socket(zmq.PULL)
    pull.connect(conf["signalprocessor"]["mq"])
    pull.setsockopt(zmq.RCVHWM, int(conf.get("signalprocessor", {}).get("rcv_hwm", 10000)))
    pull.setsockopt(zmq.RCVTIMEO, 100)

    db_path = expanduser(conf["filewriter"]["database"])
    con_main = open_db(db_path)

    notify_q: "queue.Queue[int]" = queue.Queue(maxsize=100000)
    sender = SenderThread(conf, db_path, notify_q, led, led_status)
    sender.start()

    led.on(led_status)

    t = []
    fmt = "<IIfiqqibbb5xfff"
    fmt_size = struct.calcsize(fmt)

    try:
        while True:
            try:
                raw = pull.recv()
                led.off(led_status)

                try:
                    (decimation, size, base_clock, microsec, timestamp,
                     gnss_timestamp, gnss_microsec,
                     gnss_fix, gnss_siv, gnss_siu,
                     gnss_lat, gnss_lon, gnss_alt) = struct.unpack_from(fmt, raw)
                    _ = fmt_size
                except struct.error:
                    pass

                rowid = insert_packet(con_main, raw)

                try:
                    notify_q.put_nowait(rowid)
                except queue.Full:
                    print("filewriter: notify_q full, dropping notification")
                    pass

                dt = datetime.utcfromtimestamp(timestamp + microsec*1e-6)
                t.append(dt)
                if t and (t[-1] - t[0] > timedelta(seconds=2)):
                    diff = [(a - b).total_seconds()*1e3 for a, b in zip(t[1:], t[:-1])]
                    if diff:
                        _mean = np.mean(diff); _max = np.max(diff); _min = np.min(diff); _std = np.std(diff)
                        print(f"filewriter: recv intv [ms] mean={_mean:.1f} max={_max:.1f} min={_min:.1f} std={_std:.1f}")
                    t.clear()

                led.on(led_status)

            except zmq.Again:
                continue
            except KeyboardInterrupt:
                break
            except Exception:
                import traceback
                traceback.print_exc()
                led.on(led_error)
                time.sleep(0.1)

    finally:
        try:
            sender.stop()
            sender.join(timeout=1.0)
        except Exception:
            pass

        try:
            pull.close(0)
            con_main.close()
        finally:
            led.off(led_status)
            led.off(led_error)

if __name__ == "__main__":
    main()
