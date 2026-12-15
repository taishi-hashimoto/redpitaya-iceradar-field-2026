import argparse
import socket
from threading import Thread, Event
import time
from pynmeagps import NMEAReader
from rpir.gnss import GNSS


parser = argparse.ArgumentParser(description="Inspect a live NMEA TCP stream.")
parser.add_argument("host", help="NMEA source hostname or IP address")
parser.add_argument("--port", type=int, default=9001)
args = parser.parse_args()

unused = set()
gnss = GNSS()
stop_event = Event()


def updater(stop: Event):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as stream:
        stream.connect((args.host, args.port))
        nmr = NMEAReader(stream)
        for line in nmr:
            if stop.is_set():
                break
            # print(".", end="", flush=True)
            if not gnss.update(line, debug=False):
                unused.add(gnss._last[1]._msgID)


thr = Thread(target=updater, args=(stop_event,))
thr.start()
while True:
    try:
        time.sleep(1)
        print(gnss)
        print(gnss._satellites_in_view)
        # print(gnss._satellites_in_use)
    except KeyboardInterrupt:
        stop_event.set()
        thr.join()
        break
print(unused)
