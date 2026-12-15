import sys
import zmq
import struct
import time
import yaml
import math
from datetime import datetime
import random

LATITUDE = 35.7047
LONGITUDE = 139.419
ALTITUDE = 30

FIX = 1
SATTELITES_IN_VIEW = 13
SATTELITES_IN_USE  = 5

RESERVED1 = 0
RESERVED2 = 0

INTERVAL = 1  # GNSS update interval [s]

# Random walk parameters
SEED = None
SIGMA_XY_M   = 0.5    # horizontal random step [m/step]
SIGMA_ALT_M  = 0.05   # altitude random step [m/step]
DRIFT_EAST_MPS  = 0.0 # eastward drift [m/s]
DRIFT_NORTH_MPS = 0.0 # northward drift [m/s]
DRIFT_ALT_MPS   = 0.0 # upward drift [m/s]
SLEEP_SEC = 1.0       # transmit interval [s]

M_PER_DEG_LAT = 111_320.0  # distance per degree latitude [m]


def _meters_to_deg(lat_deg: float, dx_m: float, dy_m: float):
    """East dx[m], North dy[m] -> (dlat_deg, dlon_deg)"""
    lat_rad = math.radians(lat_deg)
    m_per_deg_lon = M_PER_DEG_LAT * max(1e-9, math.cos(lat_rad))
    dlat = dy_m / M_PER_DEG_LAT
    dlon = dx_m / m_per_deg_lon
    return dlat, dlon


def main():
    if len(sys.argv) == 1:
        raise RuntimeError("Path to configuration file must be specified.")
    conf = yaml.safe_load(open(sys.argv[1]))

    context2 = zmq.Context()
    socket2 = context2.socket(zmq.PUB)
    socket2.bind(conf["gnss"]["mq"])
    
    lat = float(LATITUDE)
    lon = float(LONGITUDE)
    alt = float(ALTITUDE)

    while True:
        # Random walk update
        dx_m   = random.gauss(0.0, SIGMA_XY_M)   + DRIFT_EAST_MPS  * SLEEP_SEC
        dy_m   = random.gauss(0.0, SIGMA_XY_M)   + DRIFT_NORTH_MPS * SLEEP_SEC
        dalt_m = random.gauss(0.0, SIGMA_ALT_M)  + DRIFT_ALT_MPS   * SLEEP_SEC
        dlat_deg, dlon_deg = _meters_to_deg(lat, dx_m, dy_m)
        lat += dlat_deg
        lon += dlon_deg
        alt += dalt_m
        # Timestamp
        timestamp = datetime.utcnow().timestamp()
        sec = int(timestamp)
        us = int((timestamp - sec) * 1e6)
        data = struct.pack(
            "<qibbbbifff",
            sec, us,
            FIX, SATTELITES_IN_VIEW, SATTELITES_IN_USE, RESERVED1, RESERVED2,
            float(lat), float(lon), float(alt))
        print(data)
        socket2.send(data)
        time.sleep(1)


if __name__ == "__main__":
    main()
