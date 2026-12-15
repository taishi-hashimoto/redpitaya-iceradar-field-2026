"Test for finding usable redpitaya in the candidate list."
# %%
import yaml
from os.path import dirname, join, expanduser
import subprocess
from ping3 import ping
import socket


path_yaml = expanduser("~/.rpir/config/rpir.yaml")

hosts = ["redpitaya.local"]
ips = []
for host in hosts:
    ips.append(None)
    match ping(host, timeout=1.):
        case None:  # timeout
            print(host, "timeout")
        case False:  # error
            print(host, "error")
        case _ as x:
            ip = socket.gethostbyname(host)
            print(host, x, socket.gethostbyname(host))
            ips[-1] = ip

# %%
