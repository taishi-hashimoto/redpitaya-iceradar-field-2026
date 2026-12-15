from subprocess import Popen
from ..getconf import get_conf


def main():
    path = "ringbuffer"
    conf = get_conf()
    try:
        proc = Popen([path, conf])
        proc.wait()
    except KeyboardInterrupt:
        proc.kill()
