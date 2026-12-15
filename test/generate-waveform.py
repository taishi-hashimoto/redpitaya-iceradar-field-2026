import yaml
from rpir.getconf import get_conf
from rpir.radarcontrol.waveform import generate_waveform

if __name__ == "__main__":
    conf = yaml.safe_load(open(get_conf()))
    generate_waveform(conf)
