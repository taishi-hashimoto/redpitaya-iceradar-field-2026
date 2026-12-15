import zmq
import struct


class LED:
    "Control LED on RedPitaya via apicontrol."

    def __init__(self, conf):
        self._conf = conf
        ctx = zmq.Context()
        self._sock = ctx.socket(zmq.PUSH)
        self._sock.connect(conf["led"]["mq"])
        self._sock.setsockopt(zmq.LINGER, 0)
        self._sock.setsockopt(zmq.SNDHWM, 10)
        self._sock.setsockopt(zmq.SNDTIMEO, 10)
        self._sock.setsockopt(zmq.IMMEDIATE, 1)

    def pattern(self, number, *operations):
        """Set on/off pattern for the specified LED.

        Parameters
        ==========
        number: int
            The LED number from 0 to 7.
        operations: list of (str or int, int)
            List of operation type (on/off) and its duration in milliseconds.
            For example, ["on", 300, "off", 500"] will make a pattern of 300ms
            ON and 500ms OFF, repeated.
        """
        assert 0 <= number <= 7
        assert len(operations) % 2 == 0
        command = []
        for operation, duration in zip(operations[::2], operations[1::2]):
            if operation == "on":
                operation = "1"
            elif operation == "off":
                operation = "0"
            else:
                raise ValueError("Unknown operation: " + operation)
            operation = int(operation)
            duration = int(duration)
            command.append(operation)
            command.append(duration)
        data = struct.pack("<b" + "i" * len(command), number, *command)
        try:
            self._sock.send(data, zmq.NOBLOCK)
        except zmq.Again:
            pass

    def on(self, number):
        "Turn on the specified LED."
        self.pattern(number, "on", 0)

    def off(self, number):
        "Turn off the specified LED."
        self.pattern(number, "off", 0)


def main():
    from argparse import ArgumentParser
    from rpir.getconf import load_default_conf

    argp = ArgumentParser()
    argp.add_argument(
        "-c", "--conf", type=str, default="", help="Configuration file.")
    argp.add_argument("number", type=int)
    argp.add_argument("operation", type=str, nargs="+")
    args = argp.parse_args()

    led = LED(load_default_conf())

    if len(args.operation) == 1:
        args.operation.append("0")
    led.pattern(args.number, *args.operation)


if __name__ == "__main__":
    main()
