from datetime import datetime, date, timedelta, timezone
from pynmeagps import NMEAMessage


class GNSS:
    "Second-stage GNSS parser after NMEAReader."

    def __init__(self, ttl_sec: int = 2):
        "Initialize a GNSS parser."
        self._date = None
        self._time = None
        self._fix = None
        self._satellites_in_view = {}
        self._satellites_in_use = {}
        self._lat = None
        self._lon = None
        self._alt = None
        # Last received message by NMEAReader (raw, parsed).
        self._last = None
        self._ttl = timedelta(seconds=ttl_sec)

    def clear(self):
        "Clear contents."
        self._date = None
        self._time = None
        self._fix = None
        self._satellites_in_view = {}
        self._satellites_in_use = {}
        self._lat = None
        self._lon = None
        self._alt = None

    def update(
        self,
        raw_and_parsed: tuple[bytes, NMEAMessage],
        debug: bool = False
    ) -> bool:
        """Update GNSS info from the new message read by NMEAReader.

        >>> gnss = GNSS()
        >>> reader = NMEAReader(...)
        >>> gnss.update(reader.read())
        """
        try:
            self._last = _, msg = raw_and_parsed
            # Remove old satellites in view.
            old = []
            for key, each in self._satellites_in_view.items():
                if datetime.now() - each["t"] > self._ttl:
                    old.append(key)
            for key in old:
                del self._satellites_in_view[key]
            # Remove old satellites in use.
            old = []
            for key, each in self._satellites_in_use.items():
                if datetime.now() - each["t"] > self._ttl:
                    old.append(key)
            for key in old:
                del self._satellites_in_use[key]
            # Get new message.
            {
                "GGA": self._parse_GGA,
                "ZDA": self._parse_ZDA,
                "GSV": self._parse_GSV,
                "GSA": self._parse_GSA,
                "RMC": self._parse_RMC,
            }.get(msg._msgID, self._noop)(msg)  # might raise Noop.
            return True
        except GNSS.Noop:
            if debug:
                print(msg)
            return False
        except Exception:
            if debug:
                import traceback
                import sys
                traceback.print_exc(file=sys.stderr)
                print(self._last)
            return False

    def _parse_latlon(self, msg):
        "Internal lat/lon parser."
        ns = 1 if msg.NS == "N" else -1
        ew = 1 if msg.EW == "E" else -1
        self._lat = ns * abs(msg.lat)
        self._lon = ew * abs(msg.lon)

    def _parse_GGA(self, msg: NMEAMessage):
        "Position Response Message"
        self._parse_latlon(msg)

        # Alt
        alt_unit = 1
        if msg.altUnit != "M":
            raise NotImplementedError
        self._alt = msg.alt * alt_unit

        self._fix = msg.quality
        self._time = msg.time

    def _parse_ZDA(self, msg: NMEAMessage):
        "Time and Date Response Message"
        self._time = msg.time
        self._date = date(msg.year, msg.month, msg.day)

    def _parse_GSV(self, msg: NMEAMessage):
        "Satellites-in-View Response Message"
        talker = msg._talker
        for i in range(1, 5):
            svid = getattr(msg, f"svid_{i:02d}")
            if not svid:
                continue
            self._satellites_in_view[(talker, svid)] = {
                "t": datetime.now(),
                "az": getattr(msg, f"az_{i:02d}"),
                "el": getattr(msg, f"elv_{i:02d}"),
                "cn": getattr(msg, f"cno_{i:02d}"),
            }

    def _parse_GSA(self, msg: NMEAMessage):
        "Satellites Used Response Message"
        talker = msg._talker
        for i in range(1, 13):
            svid = getattr(msg, f"svid_{i:02d}")
            if not svid:
                continue
            self._satellites_in_use[(talker, svid)] = {
                "t": datetime.now(),
            }

    def _parse_RMC(self, msg: NMEAMessage):
        "Recommended Minimum Course Response Message"
        self._time = msg.time
        self._date = msg.date
        self._fix = {"N": 0, "A": 1, "D": 2}[msg.posMode]  # quality
        self._parse_latlon(msg)

    def _noop(self, _: NMEAMessage):
        "Does nothing, just ignore the message."
        raise GNSS.Noop

    @property
    def nsatellites_in_view(self) -> int:
        "The number of satellites in view."
        return len(self._satellites_in_view)

    @property
    def nsatellites_in_use(self) -> int:
        "The number of satellites in use."
        return len(self._satellites_in_use)

    @property
    def timestamp(self) -> int:
        "Datetime in unix timestamp."
        return int(self.datetime.timestamp())

    @property
    def datetime(self) -> datetime:
        "Datetime."
        default = datetime.fromtimestamp(0, timezone.utc)
        if self._date:
            default = default.replace(
                year=self._date.year,
                month=self._date.month,
                day=self._date.day)
        if self._time:
            default = default.replace(
                hour=self._time.hour,
                minute=self._time.minute,
                second=self._time.second)
        return default

    @property
    def latitude(self) -> float:
        "Latitude in degrees (+: N, -: S)."
        if self._lat is None:
            return float("nan")
        else:
            return self._lat

    @property
    def longitude(self) -> float:
        "Longitude in degrees (+: E, -: W)."
        if self._lat is None:
            return float("nan")
        else:
            return self._lon

    @property
    def altitude(self) -> float:
        "Altitude in meter."
        if self._alt is None:
            return float("nan")
        else:
            return self._alt

    @property
    def fix(self) -> int:
        "Fix status (0: No fix, 1: single, 2: differential)."
        if self._fix is None:
            return 0
        else:
            return self._fix

    def __str__(self) -> str:
        return "{fix}[{dt}] {lat:7.3f}° {lon:8.3f}° {alt:8.2f} m ({nv:02d}/{nu:02d})".format(
            fix='*' if self.fix > 0 else ' ',
            nv=self.nsatellites_in_view,
            nu=self.nsatellites_in_use,
            dt=self.datetime.strftime("%Y/%m/%d %H:%M:%S"),
            lat=self.latitude,
            lon=self.longitude,
            alt=self.altitude,
        )

    def __repr__(self) -> str:
        return str(self)

    class Noop(Exception):
        pass
