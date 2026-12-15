import sys
import yaml
from os.path import expanduser
import socket
import subprocess
from ping3 import ping
from threading import Thread
from queue import Queue


def get_host_ip(hosts: list[str], index: int | None = 0):
    """Resolve usable host name -> IP from given candidates."""
    q = Queue()
    ips = {host: None for host in hosts}
    threads = []
    for host in hosts:
        thread = Thread(target=_child, args=(q, host,))
        thread.start()
        threads.append(thread)
    for thread in threads:
        thread.join()
    for thread in threads:
        host, ip = q.get()
        ips[host] = ip
        q.task_done()
    if index is None:
        return ips
    else:
        return next(filter(lambda kv: kv[1] is not None, ips.items()))[0]


def _child(q: Queue, host: str):
    match ping(host, timeout=1):
        case None | False:
            q.put((host, None))
        case _:
            q.put((host, socket.gethostbyname(host)))


def find_rp():
    with open(expanduser("~/.rpir/config/rpir.yaml")) as f:
        conf = yaml.safe_load(f)
        print(get_host_ip(conf["radarcontrol"]["hosts"], None))


def connect():
    with open(expanduser("~/.rpir/config/rpir.yaml")) as f:
        conf = yaml.safe_load(f)
        ip = get_host_ip(conf["radarcontrol"]["hosts"])
        subprocess.run([
            "ssh", f"root@{ip}"
        ])


def logview():
    with open(expanduser("~/.rpir/config/rpir.yaml")) as f:
        conf = yaml.safe_load(f)
        ip = get_host_ip(conf["radarcontrol"]["hosts"])
        subprocess.run([
            "ssh", f"root@{ip}", "journalctl", "-f", "-b"
        ])
