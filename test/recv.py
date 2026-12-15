
from os.path import join, dirname
import struct
import math
import zmq
import yaml
from datetime import datetime
import numpy as np
import matplotlib.pyplot as plt

speed_of_light = 299792458

conf = yaml.safe_load(open(join(dirname(__file__), "..", "config", "rpir.yaml")))


context = zmq.Context()
socket = context.socket(zmq.PULL)
socket.connect(conf["signalprocessor"]["mq"])


MSPS = 250
decimation = conf["redpitaya"]["decimation"]
range_max = conf["ringbuffer"]["range_max"]

sampling_rate = MSPS*1e6 / decimation

fast_time = range_max / speed_of_light * 2

block_size = math.ceil(fast_time * sampling_rate)

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 5))
while True:

    raw = socket.recv()
    # size1
    size, microsec, timestamp = struct.unpack_from("<Iiq", raw)
    # data1
    data1 = np.frombuffer(raw, count=size, offset=16)
    # data2
    data2 = np.frombuffer(raw, count=size, offset=16 + 8*size)
    
    ax1.clear()
    ax2.clear()
    ax1.plot(data1)
    ax2.plot(data2)
    fig.suptitle(datetime.utcfromtimestamp(timestamp + microsec*1e-6))
    fig.tight_layout()
    fig.savefig("test/recv.png")