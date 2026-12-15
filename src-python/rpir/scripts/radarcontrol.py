"Main program of redpitaya-iceradar."
import yaml
from os.path import expanduser
from argparse import ArgumentParser

from ..radarcontrol.waveform import generate_waveform
from ..radarcontrol.server import Server
from ..radarcontrol.client import Client


def main():
    argp = ArgumentParser(
        prog="rpir-radarcontrol",
        description="Controller process of the RedPitaya Ice Radar."
    )
    argp.add_argument(
        "conf",
        nargs="?",
        help="Path to configuration file.",
        type=str,
        default=expanduser("~/.rpir/config/rpir.yaml"),
        metavar="CONFIG.YAML",
    )
    argp.add_argument(
        "--check-waveform",
        action="store_true",
        help="Check plot for designed waveform."
    )
    argp.add_argument(
        "--server",
        action="store_true",
        help="Start the radar control server.",
    )
    argp.add_argument(
        "--host",
        type=str,
        help="[Client] Host address of the radarcontrol server.",
        default=None,
    )
    args = argp.parse_args()

    # Load configuration.
    conf = yaml.safe_load(open(args.conf))

    # Generate the waveform files.
    if args.check_waveform:
        generate_waveform(conf, args.check_waveform)
        return

    if args.server:
        # Start the radar control server.
        Server(args.conf)
        return

    # Otherwise start client program.
    Client(args.conf, host=args.host)


if __name__ == "__main__":
    main()
