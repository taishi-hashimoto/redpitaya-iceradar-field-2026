# %%
from mmap import mmap
from argparse import ArgumentParser
from datetime import datetime
from os.path import join
import numpy as np
import struct
import zmq
import yaml
import time

C_0 = 299792458
DEV_SHM = "/dev/shm"


def main():
    argp = ArgumentParser()
    argp.add_argument("config", help="Path to configuration file.")
    argp.add_argument("-i", "--interval", type=float, default=0.02, help="IPP in seconds.")
    argp.add_argument("-r", "--rate", type=float, default=250, help="Base sampling rate in MSPS.")
    args = argp.parse_args()
    with open(args.config) as f:
        conf = yaml.safe_load(f)

    sleep_time = args.interval

    context = zmq.Context()
    socket = context.socket(zmq.PUSH)
    socket.bind(conf["ringbuffer"]["mq"])

    block_count = conf["ringbuffer"]["nblocks"]

    decimation = conf["ringbuffer"]["decimation"]
    nsamples = conf["ringbuffer"]["nsamples"]
    sampling_rate = args.rate * 1e6 / decimation
    path_ch1 = join(DEV_SHM, conf["ringbuffer"]["ch1"]["file"])
    path_ch2 = join(DEV_SHM, conf["ringbuffer"]["ch2"]["file"])

    fast_time = nsamples / sampling_rate

    block_size = nsamples
    data_bytes = block_size * 4  # int16_t
    block_bytes = 16 + data_bytes

    total_bytes = block_bytes * block_count
    print(f"fast_time: {fast_time * 1e6} us")
    print(f"sampling_rate: {sampling_rate / 1e6} MHz")

    print(f"block_size: {block_size}")
    print(f"total_bytes: {total_bytes}")

    rng = np.random.default_rng(1234)

    # poller = zmq.Poller()
    # poller.register(socket, zmq.POLLIN)
    # poller.poll()

    with open(path_ch1, "wb") as ch1, open(path_ch2, "wb") as ch2:
        ch1.write(bytes([0] * total_bytes))
        ch2.write(bytes([0] * total_bytes))

    with open(path_ch1, "r+b") as ch1, open(path_ch2, "r+b") as ch2:
        mm1 = mmap(ch1.fileno(), 0)
        mm2 = mmap(ch2.fileno(), 0)
        iblk = 0
        while True:
            timestamp = datetime.utcnow().timestamp()
            microsec = int((timestamp - int(timestamp)) * 1e6)
            timestamp = int(timestamp)
            # print(timestamp, microsec)
            # Write lock.
            state_start = block_bytes * iblk
            state_end = state_start + 1
            if struct.unpack("<B", mm1[state_start:state_end]) in [1, 2]:
                print("Writing too fast, waiting...")
                time.sleep(sleep_time)
                continue
            mm1[state_start:state_end] = struct.pack("<B", 1)
            mm2[state_start:state_end] = struct.pack("<B", 1)
            # Flags, not used.
            flag_start = state_end
            flag_end = flag_start + 1
            # Size
            size_start = flag_end
            size_end = size_start + 2
            mm1[size_start:size_end] = struct.pack("<H", block_size)
            mm2[size_start:size_end] = struct.pack("<H", block_size)
            # microsec
            microsec_start = size_end
            microsec_end = microsec_start + 4
            mm1[microsec_start:microsec_end] = struct.pack("<I", microsec)
            mm2[microsec_start:microsec_end] = struct.pack("<I", microsec)
            # timestamp
            timestamp_start = microsec_end
            timestamp_end = timestamp_start + 8
            mm1[timestamp_start:timestamp_end] = struct.pack("<Q", timestamp)
            mm2[timestamp_start:timestamp_end] = struct.pack("<Q", timestamp)
            # data
            data_start = timestamp_end
            data_end = data_start + data_bytes
            block = rng.uniform(-1.0, 1.0, size=block_size).astype('<f4')
            mm1[data_start:data_end] = block.view(np.uint8)
            mm2[data_start:data_end] = block.view(np.uint8)
            # Write done.
            mm1[state_start:state_end] = struct.pack("<B", 2)
            mm2[state_start:state_end] = struct.pack("<B", 2)

            socket.send(struct.pack("<I", iblk))
            # To next block.
            iblk += 1
            iblk %= block_count
            # Wait for some.
            time.sleep(sleep_time)
    # %%
