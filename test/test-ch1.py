# %%
from mmap import mmap
from datetime import datetime
from os.path import join, dirname
import math
import struct
import zmq
import yaml

conf = yaml.safe_load(open(join(dirname(__file__), "rprb.yaml")))

speed_of_light = 299792458


context = zmq.Context()
socket = context.socket(zmq.SUB)
socket.setsockopt(zmq.SUBSCRIBE, b"")
socket.connect(conf["ringbuffer"]["mq"])

block_count = conf["ringbuffer"]["nblocks"]

MSPS = 250
decimation = conf["redpitaya"]["decimation"]
range_max = conf["ringbuffer"]["range_max"]

sampling_rate = MSPS*1e6 / decimation

fast_time = range_max / speed_of_light * 2

block_size = math.ceil(fast_time * sampling_rate)


block_bytes = 16 + block_size*4
print(f"fast_time: {fast_time*1e6} us")
print(f"sampling_rate: {sampling_rate/1e6} MHz")

print(f"block_size: {block_size}")
print(f"total_bytes: {block_bytes*block_count}")

# poller = zmq.Poller()
# poller.register(socket, zmq.POLLIN)
# poller.poll()

with open("/dev/shm/ch1", "r+b") as f:
    mm = mmap(f.fileno(), 0)
    while True:
        # poller.poll()
        index, = struct.unpack("<Q", socket.recv())
        
        state, flag, size, microsec, timestamp, *values = struct.unpack_from("<BBHIQ" + "f"*block_size, mm, block_bytes*index)
        print(len(values))
        head_start = block_bytes*index
        head_end = head_start + 1
        mm[head_start:head_end] = struct.pack("<B", 3)
        print(index, datetime.fromtimestamp(timestamp), microsec, state, bin(flag)[2:], size, values[:size])
    values
# %%
