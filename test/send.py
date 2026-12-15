
from os.path import join, dirname
import struct
import time
import math
import zmq
import yaml
from datetime import datetime, timedelta
import numpy as np
import matplotlib.pyplot as plt
from io import BytesIO

speed_of_light = 299792458

conf = yaml.safe_load(open(join(dirname(__file__), "..", "config", "rpir.yaml")))


context = zmq.Context()
socket = context.socket(zmq.PUSH)
socket.bind(conf["signalprocessor"]["mq"])

MSPS = 250
decimation = conf["redpitaya"]["decimation"]
range_max = conf["ringbuffer"]["range_max"]

sampling_rate = MSPS*1e6 / decimation

fast_time = range_max / speed_of_light * 2

block_size = math.ceil(fast_time * sampling_rate)

interval = timedelta(seconds=1)

while True:
    with BytesIO() as f:
        t = datetime.now().timestamp()
        s = int(t)
        us = int((t - s)*1e6)
        f.write(struct.pack("<Iiq", block_size, us, s))
        f.write(np.random.normal(size=block_size).tobytes())
        f.write(np.random.normal(size=block_size).tobytes())
        socket.send(f.getvalue())
    time.sleep(interval.total_seconds())