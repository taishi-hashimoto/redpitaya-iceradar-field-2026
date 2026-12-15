# %%
from argparse import ArgumentParser
from os.path import expanduser
import sys
import yaml
import numpy as np
import matplotlib.pyplot as plt


argp = ArgumentParser()
argp.add_argument("-c", "--conf", type=str, default=expanduser("~/.rpir/config/rpir.yaml"))
argp.add_argument("-1", "--ch1", type=str, default="/dev/shm/ch1")
argp.add_argument("-2", "--ch2", type=str, default="/dev/shm/ch2")
args = argp.parse_args()

conf = yaml.safe_load(open(args.conf))

print(conf)


ch1 = np.fromfile(args.ch1, dtype=np.int16)
ch2 = np.fromfile(args.ch2, dtype=np.int16)

print(ch1.shape)

nblocks = conf["ringbuffer"]["nblocks"]

ch1 = ch1.reshape((nblocks, -1))

print(ch1.shape)

m = plt.pcolormesh(ch1)
plt.colorbar(m)
plt.clim(0, 10000)
plt.savefig("ch1.png")
# %%
