"Simple A scope indicator"
import struct
from argparse import ArgumentParser
import curses
from threading import Thread
from queue import Queue
from datetime import datetime
from os.path import isfile, expanduser
import zmq
import yaml
import numpy as np
from cuiplotlib.axes import Axes
from cuiplotlib.logging import MQOut


# Header format.
HEADER_FORMAT = "<IIfiqqibbb5xfff"

DEFAULT_CONFIG = expanduser("~/.rpir/config/rpir.yaml")


class Ascope:
    def __init__(self, args):
        self._args = args
        self._q = Queue()
        self._mqout = MQOut()
        self._mq = args.mq
        if args.mq is None and isfile(DEFAULT_CONFIG):
            with open(DEFAULT_CONFIG) as f:
                conf = yaml.safe_load(f)
                self._mq = conf["filerecv"].get("mq", "ipc:///tmp/rpir-file")
        else:
            raise RuntimeError(f"No 0mq specified by option (-q) or {DEFAULT_CONFIG}.")
        self._reader = Thread(target=self.reader, daemon=True)
        self._reader.start()

    def reader(self):
        args = self._args
        ctx = zmq.Context()
        sock = ctx.socket(zmq.SUB)
        sock.setsockopt(zmq.SUBSCRIBE, args.topic.encode())
        sock.connect(self._mq)
        while True:
            raw = sock.recv()
            # Header
            (
                decimation, size, base_clock,
                microsec, timestamp,
                gnss_timestamp, gnss_microsec,
                gnss_fix, gnss_satellites_in_view, gnss_satellites_in_use,
                gnss_lat, gnss_lon, gnss_alt
            ) = struct.unpack_from(HEADER_FORMAT, raw)
            offset = struct.calcsize(HEADER_FORMAT)
            ch1 = np.frombuffer(raw, count=size, offset=offset, dtype=np.float64)
            ch2 = np.frombuffer(raw, count=size, offset=offset + 8 * size, dtype=np.float64)
            dt = datetime.utcfromtimestamp(timestamp + microsec * 1e-6)
            dt_gnss = datetime.utcfromtimestamp(
                gnss_timestamp + gnss_microsec * 1e-6)
            gnss = {
                "dt": dt_gnss,
                "fix": gnss_fix > 0,
                "satellites_in_view": gnss_satellites_in_view,
                "satellites_in_use": gnss_satellites_in_use,
                "latitude": gnss_lat,
                "longitude": gnss_lon,
                "altitude": gnss_alt
            }
            self._q.put((dt, gnss, ch1, ch2, base_clock / decimation))

    def plotter(self, stdscr: curses.window):
        curses.curs_set(0)
        stdscr.nodelay(True)
        nave = self._args.nave
        ax = Axes(stdscr, 10, 2, 30)
        ax2 = Axes(stdscr, ax.right + 1, 2)
        ax.set_xlim(self._args.xmin, self._args.xmax)
        ax.set_ylim(self._args.ymin, self._args.ymax)
        while True:
            try:
                dt, gnss, ch1, ch2, sampling_rate = self._q.get()
                if dt is None:
                    continue
                stdscr.clear()
                x = np.arange(len(ch1)) / sampling_rate * 1e6 * nave  # us

                if nave != 1:
                    kernel = [1 / nave] * nave
                    ch1 = np.convolve(ch1, kernel, mode="same")[::nave]
                    ch2 = np.convolve(ch2, kernel, mode="same")[::nave]

                if self._args.dB:
                    ch1 = 20 * np.log10(abs(ch1))
                    ch2 = 20 * np.log10(abs(ch2))
                if self._args.auto:
                    q = [self._args.percentile, 50, 100 - self._args.percentile]
                    ymin, ymed, ymax = np.nanpercentile(ch2, q)
                    yoff = max(1, min(np.abs(ymin), np.abs(ymax)))
                    # print(ymin, ymed, ymax, yoff, file=self._mqout, flush=True)
                    ax.set_ylim(ymed - yoff, ymed + yoff)

                ax.bar(x, ch2, c="y")
                ax.bar(x, ch2, c="m")

                ax2.write(0, ax2.left + 0, self._mq)
                ax2.write(1, ax2.left + 0, dt.strftime("pc:   %Y-%m-%d %H:%M:%S.%f")[:-3])
                ax2.write(2, ax2.left + 0, "GNSS:")
                for i, (key, value) in enumerate(gnss.items(), 3):
                    if isinstance(value, float):
                        fmt = ".3f"
                    else:
                        fmt = ""
                    ax2.write(i, ax2.left + 0, f"  {key}: {value:{fmt}}")
                stdscr.refresh()
                self._q.task_done()
            except KeyboardInterrupt:
                break


def main():
    argp = ArgumentParser()
    argp.add_argument("-q", "--mq", default=None)
    argp.add_argument("-t", "--topic", default="")
    argp.add_argument("--nave", default=1)
    argp.add_argument("-a", "--auto", action="store_true")
    argp.add_argument("--xmin", type=float, default=None)
    argp.add_argument("--xmax", type=float, default=None)
    argp.add_argument("--ymin", type=float, default=None)
    argp.add_argument("--ymax", type=float, default=None)
    argp.add_argument("-p", "--percentile", type=float, default=5)
    argp.add_argument("-d", "--dB", action="store_true")
    args = argp.parse_args()
    ascope = Ascope(args)
    curses.wrapper(ascope.plotter)


if __name__ == "__main__":
    main()