# %%
from mmap import mmap
from datetime import datetime
import struct
import zmq

context = zmq.Context()
socket = context.socket(zmq.SUB)
socket.setsockopt(zmq.SUBSCRIBE, b"")
socket.bind("tcp://127.0.0.1:5184")

block_count = 10
block_size = 10

block_bytes = 16 + block_size*4

poller = zmq.Poller()
poller.register(socket, zmq.POLLIN)
poller.poll()

with open("/dev/shm/test", "r+b") as f:
    mm = mmap(f.fileno(), 0)
    while True:
        poller.poll()
        index, = struct.unpack("<Q", socket.recv())
        
        state, flag, size, microsec, timestamp, *values = struct.unpack_from("<BBHIQ" + "f"*block_size, mm, block_bytes*index)
        head_start = block_bytes*index
        head_end = head_start + 1
        mm[head_start:head_end] = struct.pack("<B", 3)
        print(index, datetime.fromtimestamp(timestamp), state, bin(flag)[2:], size, values)
    values
# %%
