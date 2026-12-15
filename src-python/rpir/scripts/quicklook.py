#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dump/plot packets.{ch1,ch2,GNSS} from an SQLite file.
"""

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.dates import DateFormatter
import matplotlib.dates as mdates


def _parse_args():
    p = argparse.ArgumentParser(formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument(
        "db",
        nargs="?",
        default=str(Path.home() / ".rpir" / "data.sqlite3"),
        help="SQLite file path",
    )
    p.add_argument("-b", "--begin", help="Begin time (ISO8601, e.g., 2025-10-08T12:00:00Z)")
    p.add_argument("-e", "--end", help="End time (ISO8601)")
    p.add_argument(
        "--no-gnss",
        action="store_true",
        help="Use recv_ts (TEXT ISO8601) instead of GNSS time for range & plotting time-axis",
    )
    p.add_argument(
        "-1",
        dest="use_ch1",
        action="store_true",
        help="Use CH1 only (if neither -1 nor -2 given, both)",
    )
    p.add_argument(
        "-2",
        dest="use_ch2",
        action="store_true",
        help="Use CH2 only (if neither -1 nor -2 given, both)",
    )
    p.add_argument("--csv", action="store_true", help="Export CSV instead of images")
    p.add_argument(
        "--directory", default=".", help="Output directory (for CSV or images)"
    )
    p.add_argument(
        "--save", action="store_true", help="Save figures to files (do not show)"
    )
    return p.parse_args()


def _to_epoch_seconds(s: str) -> float:
    if s.endswith("Z"):
        dt = datetime.fromisoformat(s[:-1]).replace(tzinfo=timezone.utc)
    else:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _iso_utc_from_epoch(e: float) -> str:
    return datetime.utcfromtimestamp(e).replace(tzinfo=timezone.utc).isoformat()


def _get_latest_range(conn: sqlite3.Connection, use_gnss: bool):
    cur = conn.cursor()
    if use_gnss:
        cur.execute("SELECT MAX(gnss_timestamp + gnss_microsec*1e-6) FROM packets")
        row = cur.fetchone()
        if row is None or row[0] is None:
            return None, None
        end_epoch = float(row[0])
        begin_epoch = end_epoch - 3600.0
        return _iso_utc_from_epoch(begin_epoch), _iso_utc_from_epoch(end_epoch)
    else:
        cur.execute("SELECT MAX(recv_ts) FROM packets")
        row = cur.fetchone()
        if row is None or row[0] is None:
            return None, None
        end_iso = row[0]
        end_ts = pd.Timestamp(end_iso)
        begin_ts = end_ts - pd.Timedelta(hours=1)
        return begin_ts.isoformat(), end_ts.isoformat()


def _query_packets(conn: sqlite3.Connection, use_gnss: bool, begin: str, end: str):
    cur = conn.cursor()
    if use_gnss:
        t0 = _to_epoch_seconds(begin)
        t1 = _to_epoch_seconds(end)
        sql = """
        SELECT id, recv_ts, size, decimation, base_clock,
               timestamp, microsec,
               gnss_timestamp, gnss_microsec,
               gnss_fix, gnss_siv, gnss_siu,
               gnss_lat, gnss_lon, gnss_alt,
               ch1, ch2
        FROM packets
        WHERE (gnss_timestamp + gnss_microsec*1e-6) BETWEEN ? AND ?
        ORDER BY gnss_timestamp, gnss_microsec, id
        """
        cur.execute(sql, (t0, t1))
    else:
        sql = """
        SELECT id, recv_ts, size, decimation, base_clock,
               timestamp, microsec,
               gnss_timestamp, gnss_microsec,
               gnss_fix, gnss_siv, gnss_siu,
               gnss_lat, gnss_lon, gnss_alt,
               ch1, ch2
        FROM packets
        WHERE recv_ts BETWEEN ? AND ?
        ORDER BY recv_ts, id
        """
        cur.execute(sql, (begin, end))
    rows = cur.fetchall()
    cols = [d[0] for d in cur.description]
    return rows, cols


def _blobs_to_arrays(rows, cols, want_ch1: bool, want_ch2: bool, use_gnss: bool):
    idx = {c: i for i, c in enumerate(cols)}
    times_iso, times_epoch, meta = [], [], []
    ch1_list, ch2_list = [], []
    max_len = 0

    for r in rows:
        if use_gnss:
            ge = r[idx["gnss_timestamp"]] + r[idx["gnss_microsec"]] / 1e6
            times_epoch.append(ge)
            times_iso.append(_iso_utc_from_epoch(ge))
        else:
            iso = r[idx["recv_ts"]]
            times_iso.append(iso)
            times_epoch.append(
                pd.Timestamp(iso)
                .to_datetime64()
                .astype("datetime64[ns]")
                .astype(np.int64)
                / 1e9
            )

        meta.append(
            {
                "id": r[idx["id"]],
                "lat": r[idx["gnss_lat"]],
                "lon": r[idx["gnss_lon"]],
                "alt": r[idx["gnss_alt"]],
                "size": r[idx["size"]],
                "decimation": r[idx["decimation"]],
                "base_clock": r[idx["base_clock"]],
            }
        )

        size = r[idx["size"]]
        max_len = max(max_len, size)
        if want_ch1:
            ch1_blob = r[idx["ch1"]]
            ch1_list.append(np.frombuffer(ch1_blob, dtype="<f8", count=size, offset=0))
        if want_ch2:
            ch2_blob = r[idx["ch2"]]
            ch2_list.append(np.frombuffer(ch2_blob, dtype="<f8", count=size, offset=0))

    def stack_pad(seq):
        if not seq:
            return None
        out = np.full((len(seq), max_len), np.nan)
        for i, a in enumerate(seq):
            out[i, : a.size] = a
        return out

    ch1_mat = stack_pad(ch1_list) if want_ch1 else None
    ch2_mat = stack_pad(ch2_list) if want_ch2 else None

    dt_s = 1.0 / meta[0]["base_clock"] / meta[0]["decimation"] if meta else 1.0 / 250_000_000.0

    fast_time_us = np.arange(max_len) * dt_s * 1e6
    gnss_df = pd.DataFrame(
        {
            "time": times_iso,
            "lat": [m["lat"] for m in meta],
            "lon": [m["lon"] for m in meta],
            "alt": [m["alt"] for m in meta],
        }
    )
    return (
        ch1_mat,
        ch2_mat,
        fast_time_us,
        np.array(times_iso),
        np.array(times_epoch),
        gnss_df,
    )


def _range_slug(begin, end):
    b = (
        pd.Timestamp(begin).tz_localize("UTC")
        if pd.Timestamp(begin).tz is None
        else pd.Timestamp(begin).tz_convert("UTC")
    )
    e = (
        pd.Timestamp(end).tz_localize("UTC")
        if pd.Timestamp(end).tz is None
        else pd.Timestamp(end).tz_convert("UTC")
    )
    return f"{b.strftime('%Y%m%d.%H%M%S')}-{e.strftime('%Y%m%d.%H%M%S')}"


def _save_csvs(
    outdir,
    _use_gnss,
    begin,
    end,
    times_iso,
    fast_time_us,
    ch1_mat,
    ch2_mat,
    gnss_df,
    want_ch1,
    want_ch2,
):
    outdir.mkdir(parents=True, exist_ok=True)
    slug = _range_slug(begin, end)
    col_names = [f"{t:.3f}" for t in fast_time_us]
    if want_ch1 and ch1_mat is not None:
        df1 = pd.DataFrame(ch1_mat, columns=col_names)
        df1.insert(0, "time", times_iso)
        df1.to_csv(outdir / f"{slug}-ch1.csv", index=False)
    if want_ch2 and ch2_mat is not None:
        df2 = pd.DataFrame(ch2_mat, columns=col_names)
        df2.insert(0, "time", times_iso)
        df2.to_csv(outdir / f"{slug}-ch2.csv", index=False)
    gnss_df.to_csv(outdir / f"{slug}-gnss.csv", index=False)


def _imshow_with_datetime(ax, mat, fast_time_us, times_iso, title):
    """Y軸反転 + X軸datetime + ±同レンジ"""
    if mat is None:
        return
    t_dt = pd.to_datetime(times_iso)
    x_min, x_max = mdates.date2num(t_dt[0]), mdates.date2num(t_dt[-1])
    vabs = np.nanmax(np.abs(mat))
    im = ax.imshow(
        mat.T,
        aspect="auto",
        origin="lower",
        cmap="seismic",
        extent=[x_min, x_max, fast_time_us[0], fast_time_us[-1]],
        vmin=-vabs,
        vmax=vabs,
    )
    ax.invert_yaxis()
    ax.xaxis_date()
    ax.tick_params(axis="x", rotation=30)
    ax.xaxis.set_major_formatter(DateFormatter("%m/%d %H"))
    ax.yaxis.set_major_formatter("{x:g} us")
    ax.set_title(title)
    plt.colorbar(im, ax=ax, label="Amplitude [a.u.]")


def _plot_and_save(
    outdir,
    show_flag,
    _use_gnss,
    begin,
    end,
    fast_time_us,
    times_iso,
    ch1_mat,
    ch2_mat,
    gnss_df,
    want_ch1,
    want_ch2,
):
    if show_flag:
        figs = []
        if want_ch1:
            dc1 = np.nanmedian(ch1_mat)
            f1, a1 = plt.subplots(figsize=(10, 6))
            _imshow_with_datetime(
                a1,
                ch1_mat - dc1,
                fast_time_us,
                times_iso,
                f"CH1 (DC={dc1:.4g})\n{begin}–{end}",
            )
            f1.tight_layout()
            figs.append(f1)
        if want_ch2:
            dc2 = np.nanmedian(ch2_mat)
            f2, a2 = plt.subplots(figsize=(10, 6))
            _imshow_with_datetime(
                a2,
                ch2_mat - dc2,
                fast_time_us,
                times_iso,
                f"CH2 (DC={dc2:.4g})\n{begin}–{end}",
            )
            f2.tight_layout()
            figs.append(f2)
        if not gnss_df.empty:
            fg, ag = plt.subplots(figsize=(8, 6))
            sc = ag.scatter(gnss_df["lon"], gnss_df["lat"], c=gnss_df["alt"], s=16)
            ag.plot(gnss_df["lon"], gnss_df["lat"], alpha=0.4)
            ag.set_xlabel("Longitude [deg]")
            ag.set_ylabel("Latitude [deg]")
            ag.set_title("GNSS track colored by altitude")
            plt.colorbar(sc, ax=ag, label="Altitude [m]")
            fg.tight_layout()
            figs.append(fg)
        if figs:
            plt.show()
        return
    if want_ch1:
        f, a = plt.subplots(figsize=(10, 6))
        _imshow_with_datetime(
            a, ch1_mat, fast_time_us, times_iso, f"CH1 (±equal range)\n{begin}–{end}"
        )
        outdir.mkdir(exist_ok=True)
        f.savefig(outdir / "ch1.png", dpi=150)
        plt.close(f)
    if want_ch2:
        f, a = plt.subplots(figsize=(10, 6))
        _imshow_with_datetime(
            a, ch2_mat, fast_time_us, times_iso, f"CH2 (±equal range)\n{begin}–{end}"
        )
        outdir.mkdir(exist_ok=True)
        f.savefig(outdir / "ch2.png", dpi=150)
        plt.close(f)
    if not gnss_df.empty:
        f, a = plt.subplots(figsize=(8, 6))
        sc = a.scatter(gnss_df["lon"], gnss_df["lat"], c=gnss_df["alt"], s=16)
        a.plot(gnss_df["lon"], gnss_df["lat"], alpha=0.4)
        a.set_xlabel("Longitude [deg]")
        a.set_ylabel("Latitude [deg]")
        a.set_title("GNSS track colored by altitude")
        plt.colorbar(sc, ax=a, label="Altitude [m]")
        outdir.mkdir(exist_ok=True)
        f.savefig(outdir / "gnss.png", dpi=150)
        plt.close(f)


def main():
    "main"
    args = _parse_args()
    outdir = Path(args.directory)
    use_gnss = not args.no_gnss
    want_ch1 = args.use_ch1 or (not args.use_ch1 and not args.use_ch2)
    want_ch2 = args.use_ch2 or (not args.use_ch1 and not args.use_ch2)
    conn = sqlite3.connect(args.db)
    conn.row_factory = None
    begin, end = args.begin, args.end
    if begin is None or end is None:
        auto_begin, auto_end = _get_latest_range(conn, use_gnss)
        if not auto_begin:
            print("No data.")
            return
        begin = begin or auto_begin
        end = end or auto_end
    rows, cols = _query_packets(conn, use_gnss, begin, end)
    if not rows:
        print("No rows in range.")
        return
    ch1, ch2, ft, ti, _te, gnss = _blobs_to_arrays(
        rows, cols, want_ch1, want_ch2, use_gnss
    )
    if args.csv:
        _save_csvs(
            outdir, use_gnss, begin, end, ti, ft, ch1, ch2, gnss, want_ch1, want_ch2
        )
    else:
        show_flag = not args.save
        _plot_and_save(
            outdir,
            show_flag,
            use_gnss,
            begin,
            end,
            ft,
            ti,
            ch1,
            ch2,
            gnss,
            want_ch1,
            want_ch2,
        )


if __name__ == "__main__":
    main()
