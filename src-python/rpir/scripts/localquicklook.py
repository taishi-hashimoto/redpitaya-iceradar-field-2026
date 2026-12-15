#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Local quicklook: Display latest waveform from SQLite DB as ASCII art in console.

機能概要
- ~/.rpir/raw.sqlite3 から最新パケットを定期的に読出
- CH1/CH2 波形をコンソール上にアスキーアート表示
- メタデータ (GNSS, size, decimation) も表示
"""

import sys
import time
import sqlite3
import struct
import signal
import shutil
from os.path import expanduser
from datetime import datetime, timezone
import numpy as np

# アスキーアート表示用パラメータ
ASCII_HEIGHT = 16


def signal_handler(signum, frame):
    """Ctrl+C でクリーンに終了"""
    print("\nExit.", file=sys.stderr)
    sys.exit(0)


def open_db(db_path):
    """SQLite3 接続"""
    con = sqlite3.connect(db_path, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def fetch_latest_packet(con):
    """最新パケット1件を取得"""
    cur = con.cursor()
    cur.execute("""
    SELECT id, recv_ts, raw
    FROM packets
    ORDER BY id DESC
    LIMIT 1
    """)
    row = cur.fetchone()
    return row


def parse_waveforms(row):
    """
    sqlite3.Row から raw BLOB を解析してメタデータと波形を抽出

    raw フォーマット:
    - ヘッダー: "<IIfiqqibbb5xfff" (decimation, size, base_clock, microsec, 
      timestamp, gnss_timestamp, gnss_microsec, gnss_fix, gnss_siv, gnss_siu,
      lat, lon, alt)
    - 後に CH1/CH2 の float64 配列が続く

    Returns:
        (meta_dict, ch1_array, ch2_array) または (None, None, None)
    """
    if row is None:
        return None, None, None

    raw = row["raw"]
    if not raw:
        return None, None, None

    try:
        # ヘッダーを解析
        fmt_header = "<IIfiqqibbb5xfff"
        fmt_size = struct.calcsize(fmt_header)

        (decimation, size, base_clock, microsec, timestamp,
         gnss_timestamp, gnss_microsec,
         gnss_fix, gnss_siv, gnss_siu,
         gnss_lat, gnss_lon, gnss_alt) = struct.unpack_from(fmt_header, raw)

        # CH1/CH2 データを解析（ヘッダー後）
        # CH1: size * float64
        ch1_offset = fmt_size
        ch1_size = size * 8  # float64 = 8 bytes
        ch1_blob = raw[ch1_offset:ch1_offset + ch1_size]
        ch1 = np.frombuffer(ch1_blob, dtype="<f8", count=size)

        # CH2: size * float64
        ch2_offset = ch1_offset + ch1_size
        ch2_blob = raw[ch2_offset:ch2_offset + ch1_size]
        ch2 = np.frombuffer(ch2_blob, dtype="<f8", count=size)

    except struct.error as e:
        print(f"Error parsing raw packet: {e}", file=sys.stderr)
        return None, None, None
    except Exception as e:
        print(f"Error parsing waveforms: {e}", file=sys.stderr)
        return None, None, None

    # メタデータ辞書を作成
    meta = {
        "id": row["id"],
        "recv_ts": row["recv_ts"],
        "size": size,
        "decimation": decimation,
        "base_clock": base_clock,
        "gnss_timestamp": gnss_timestamp,
        "gnss_microsec": gnss_microsec,
        "gnss_fix": gnss_fix,
        "gnss_siv": gnss_siv,
        "gnss_siu": gnss_siu,
        "gnss_lat": gnss_lat,
        "gnss_lon": gnss_lon,
        "gnss_alt": gnss_alt,
    }

    return meta, ch1, ch2


def normalize_waveform(wf, ascii_height=ASCII_HEIGHT):
    """
    波形を (-1, 1) に正規化してアスキー表示用に変換

    Returns:
        高さ ascii_height のアスキー行番号配列
    """
    if len(wf) == 0:
        return np.array([], dtype=int)

    mn = np.nanmin(wf)
    mx = np.nanmax(wf)

    if mn == mx:
        # 定値の場合は中央に
        normalized = np.zeros_like(wf, dtype=float)
    else:
        normalized = (wf - mn) / (mx - mn) * 2 - 1

    # (-1, 1) -> (0, ascii_height-1)
    row_indices = ((1 - normalized) / 2 * (ascii_height - 1)).astype(int)
    row_indices = np.clip(row_indices, 0, ascii_height - 1)
    return row_indices


def draw_ascii_waveform(wf, width, height=ASCII_HEIGHT, label=None):
    """
    波形をアスキーアート表示向けに画面に描画

    Args:
        wf: 1D numpy.ndarray (波形サンプル)
        width: 画面幅
        height: 画面高さ
        label: 右上に表示するラベル文字列（オプション）

    Returns:
        描画済み文字列（改行付き）
    """
    if len(wf) == 0:
        return ""

    # 波形をリサンプリング（幅に合わせる）
    if len(wf) > width:
        # 間引き
        indices = np.linspace(0, len(wf) - 1, width, dtype=int)
        wf_resample = wf[indices]
    else:
        # 線形補間で埋める
        x_old = np.linspace(0, len(wf) - 1, len(wf))
        x_new = np.linspace(0, len(wf) - 1, width)
        wf_resample = np.interp(x_new, x_old, wf)

    # 正規化して行番号に変換
    row_idx = normalize_waveform(wf_resample, height)

    # キャンバスを作成
    canvas = [[' ' for _ in range(width)] for _ in range(height)]

    # プロット
    for col, row in enumerate(row_idx):
        canvas[row][col] = '█'

    # 中央に水平線を引く（基準線）
    mid_row = height // 2
    for col in range(width):
        if canvas[mid_row][col] == ' ':
            canvas[mid_row][col] = '─'

    # ラベルを右上に追加
    if label:
        label_str = str(label)
        label_len = len(label_str)
        if label_len <= width:
            start_col = width - label_len
            for i, char in enumerate(label_str):
                canvas[0][start_col + i] = char

    # 文字列化
    lines = [''.join(row) for row in canvas]
    return '\n'.join(lines)


def format_metadata(meta):
    """メタデータをフォーマット（圧縮版）"""
    if meta is None:
        return "No data available"

    lines = [
        f"ID:{meta['id']:5d} | {meta['recv_ts']}",
        f"Size:{meta['size']:6d} | Decimation:{meta['decimation']:3d} | BaseClock:{meta['base_clock'] / 1e6:.1f}MHz",
        f"GNSS:{meta['gnss_timestamp']}.{meta['gnss_microsec']:06d} | Fix:{meta['gnss_fix']} SIV:{meta['gnss_siv']} SIU:{meta['gnss_siu']}",
        f"Pos:{meta['gnss_lat']:10.6f}° {meta['gnss_lon']:10.6f}° | Alt:{meta['gnss_alt']:8.1f}m",
    ]
    return '\n'.join(lines)


def clear_screen():
    """Screen をクリア"""
    print('\033[2J\033[H', end='', flush=True)


def draw_display(meta, ch1, ch2, last_id=None, ascii_width=100):
    """全画面表示"""
    print("\033[H", end='', flush=True)  # カーソルをホーム位置に

    if meta is None or ch1 is None or ch2 is None:
        print("Waiting for data...", flush=True)
        return last_id

    if meta["id"] == last_id:
        # データが変わっていない
        return last_id

    last_id = meta["id"]

    # メタデータ
    print(format_metadata(meta), flush=True)
    print("-" * ascii_width, flush=True)
    print(draw_ascii_waveform(ch1, width=ascii_width,
          height=ASCII_HEIGHT // 2, label="CH1"), flush=True)
    print("-" * ascii_width, flush=True)
    print(draw_ascii_waveform(ch2, width=ascii_width,
          height=ASCII_HEIGHT // 2, label="CH2"), flush=True)
    print("Press Ctrl+C to exit.", flush=True)

    return last_id


def main():
    signal.signal(signal.SIGINT, signal_handler)

    db_path = expanduser("~/.rpir/raw.sqlite3")

    try:
        con = open_db(db_path)
    except sqlite3.OperationalError as e:
        print(f"Error opening database {db_path}: {e}", file=sys.stderr)
        sys.exit(1)

    # ターミナルサイズから幅を取得
    ascii_width = max(50, shutil.get_terminal_size().columns - 2)

    clear_screen()
    last_id = None
    update_interval = 1.0  # 1秒ごとに更新確認

    try:
        while True:
            try:
                row = fetch_latest_packet(con)
                meta, ch1, ch2 = parse_waveforms(row)
                last_id = draw_display(meta, ch1, ch2, last_id, ascii_width=ascii_width)
            except sqlite3.OperationalError as e:
                print(f"Database error: {e}", file=sys.stderr)
                time.sleep(update_interval)
                continue
            except Exception as e:
                import traceback
                traceback.print_exc(file=sys.stderr)
                time.sleep(update_interval)
                continue

            time.sleep(update_interval)

    finally:
        try:
            con.close()
        except:
            pass


if __name__ == "__main__":
    main()
