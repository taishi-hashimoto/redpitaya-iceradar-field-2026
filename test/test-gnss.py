
from os.path import join, dirname
import struct
import math
import zmq
import yaml
from datetime import datetime
import numpy as np
import matplotlib.pyplot as plt
from rpir.getconf import get_conf

speed_of_light = 299792458

conf = yaml.safe_load(open(get_conf()))


context = zmq.Context()
socket = context.socket(zmq.SUB)
socket.setsockopt(zmq.SUBSCRIBE, b"")
socket.connect(conf["gnss"]["mq"])


while True:

    raw = socket.recv()
    print(raw)