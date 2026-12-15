import sys
from os.path import expanduser
import yaml


def get_conf():
    if len(sys.argv) == 1:
        return expanduser("~/.rpir/config/rpir.yaml")
    else:
        return sys.argv[1]


def load_default_conf():
    return yaml.safe_load(open(expanduser("~/.rpir/config/rpir.yaml")))
