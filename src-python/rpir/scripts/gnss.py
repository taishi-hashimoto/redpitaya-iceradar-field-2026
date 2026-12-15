"GNSS NMEA-0183 message receiver."
import time
import struct
import yaml
import socket
import zmq
from threading import Thread, Event
from rpir.led import LED
from rpir.getconf import get_conf
from gpsdclient import GPSDClient


def main():
    with open(get_conf()) as f:
        conf = yaml.safe_load(f)

    # LED control.
    led = LED(conf)
    led_status = conf["led"]["gnss"]["status"]
    led_error = conf["led"]["gnss"]["error"]

    # GNSS time and position.
    context2 = zmq.Context()
    socket2 = context2.socket(zmq.PUB)
    socket2.setsockopt(zmq.LINGER, 1000)
    socket2.bind(conf["gnss"]["mq"])

    # status LED on.
    led.on(led_status)

    gnss = dict(
        fix=0,
        timestamp=0,
        nsatellites_in_view=0,
        nsatellites_in_use=0,
        latitude=0.,
        longitude=0.,
        altitude=0.,
    )

    def reset(gnss: dict):
        gnss.update(
            fix=0,
            timestamp=0,
            nsatellites_in_view=0,
            nsatellites_in_use=0,
            latitude=0.,
            longitude=0.,
            altitude=0.,
        )

    def send(gnss: dict):
        # Send time and position.
        # int64_t timestamp
        # int32_t microsec
        # uint8_t fix
        # uint8_t satellites_in_view
        # uint8_t satellites_in_use
        # uint8_t reserved
        # uint32_t reserved2
        # float lat
        # float lon
        # float alt
        socket2.send(struct.pack(
            "<qiBBB5xfff",
            gnss["timestamp"], 0,
            gnss["fix"],
            gnss["nsatellites_in_view"],
            gnss["nsatellites_in_use"],
            gnss["latitude"],
            gnss["longitude"],
            gnss["altitude"]), zmq.NOBLOCK)

    while True:
        try:
            with GPSDClient(timeout=3) as client:
                for result in client.dict_stream(convert_datetime=True, filter=["TPV", "SKY"]):
                    if result["class"] == "TPV":
                        try:
                            gnss.update(
                                fix=result["mode"],
                                timestamp=int(result["time"].timestamp()),
                                latitude=result["lat"],
                                longitude=result["lon"],
                                altitude=result["alt"],
                            )
                        except KeyError:
                            gnss.update(
                                fix=0,
                                timestamp=0,
                                latitude=0,
                                longitude=0,
                                altitude=0,
                            )
                    elif result["class"] == "SKY":
                        try:
                            nsatellites_in_view = 0
                            nsatellites_in_use = 0
                            for sat in result["satellites"]:
                                nsatellites_in_view += 1
                                if sat["used"]:
                                    nsatellites_in_use += 1
                            gnss.update(
                                nsatellites_in_view=nsatellites_in_view,
                                nsatellites_in_use=nsatellites_in_use,
                            )
                        except KeyError:
                            gnss.update(
                                nsatellites_in_view=0,
                                nsatellites_in_use=0,
                            )
                    if gnss["fix"] not in [2, 3]:
                        led.pattern(led_error, "on", 200, "off", 200)
                    else:
                        led.off(led_error)
                    # print(gps.satellites_in_view, gps.satellites_in_use, t1, lat, lon, alt, gps.fix_stat, datetime.utcfromtimestamp(gps.fix_time))
                    send(gnss)
        except socket.timeout:  # Same as no fix.
            led.pattern(led_error, "on", 200, "off", 200)
            reset(gnss)
            send(gnss)
        except KeyboardInterrupt:
            break
        except Exception:
            import traceback
            traceback.print_exc()
            led.pattern(led_error, "on", 300, "off", 300, "on", 300, "off", 1000)
            reset(gnss)
            send(gnss)
            time.sleep(3)

    # status LED off.
    led.off(led_status)
    led.off(led_error)


if __name__ == "__main__":
    main()
