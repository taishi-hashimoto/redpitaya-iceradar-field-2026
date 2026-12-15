"Submodule for waveform generation."
from posixpath import expanduser

import yaml
import json
from typing import Tuple
import numpy as np
from falcon import Request, Response, HTTP_200, HTTP_400
from rpir.waveform import (
    parse_code, encode_psk, sample_symbols, filter_envelope, design_filter,
    carrier_wave
)


def generate_waveform(
        conf: dict, check_waveform: bool = False
) -> Tuple[np.ndarray, np.ndarray]:
    "Generate waveform."
    carrier_frequency = eval(
        str(conf["waveform"]["carrier_frequency"]),
        globals(), locals())
    sampling_rate = eval(
        str(conf["waveform"]["sampling_rate"]),
        globals(), locals())
    baud_length = eval(
        str(conf["waveform"]["code"]["baud_length"]),
        globals(), locals())
    bypass_filter = conf["waveform"]["filter"]["bypass"]
    cutoff_frequency = eval(
        str(conf["waveform"]["filter"]["cutoff_frequency"]),
        globals(), locals())
    transition_width = eval(
        str(conf["waveform"]["filter"]["transition_width"]),
        globals(), locals())
    suppression_dB = eval(
        str(conf["waveform"]["filter"]["suppression_dB"]),
        globals(), locals())
    path_waveform_trig = conf["waveform"]["path"]["trigger"]
    path_waveform_data = conf["waveform"]["path"]["pulse"]
    # Parse code into phase-coded symbols.
    symbols = encode_psk(
        parse_code(
            map(str, conf["waveform"]["code"]["symbols"])))
    # Sample symbols.
    raw = sample_symbols(symbols, sampling_rate, baud_length)
    # Filter designing.
    if bypass_filter:
        env = raw
        win = []
    else:
        win = design_filter(
            sampling_rate, cutoff_frequency, transition_width, suppression_dB)
        # Filter envelope.
        env = filter_envelope(raw, win)
    # Generate the carrier wave.
    carrier = carrier_wave(env.shape, sampling_rate, carrier_frequency)
    # Generate the waveform.
    waveform = carrier * env

    # Real waveform.
    data = waveform.real.astype(np.float32)
    # data = abs(waveform).astype(np.float32)

    # Normalize data within [-1, 1].
    max_amp = np.max(np.abs(data))
    data /= max_amp

    # Trigger waveform.
    trig = np.ones_like(data, dtype=np.float32)
    trig[:, 0] = 0.

    # Check plot of waveform.
    if check_waveform:
        from numpy.fft import fftfreq, fftshift, fft
        import matplotlib.pyplot as plt
        from rpir.waveform import dB
        
        raw, env, waveform = np.atleast_2d(raw, env, waveform)
        ncodes, nsamples_raw = np.shape(raw)

        _, nsamples = np.shape(waveform)

        taxis_raw = np.arange(nsamples_raw) / sampling_rate
        taxis_filtered = (np.arange(nsamples) - len(win) / 2) / sampling_rate

        fig, axes = plt.subplots(ncodes, 1, squeeze=False)
        for ax, x in zip(axes, raw):
            ax[0].plot(taxis_raw, x.real, c="C0")
            ax[0].plot(taxis_raw, x.imag, c="C0", ls=":")
        for ax, x in zip(axes, waveform):
            ax[0].plot(taxis_filtered, x.real, ls="-", c="C1", alpha=0.5)
            ax[0].plot(taxis_filtered, x.imag, ls="-", c="C2", alpha=0.3)
        for ax, x in zip(axes, env):
            ax[0].plot(taxis_filtered, x, ls=":", c="C3")
        for ax, x in zip(axes, data):
            ax[0].plot(taxis_filtered, x, ls=":", c="C6")
        fig.tight_layout()

        faxis_raw = fftshift(fftfreq(nsamples_raw, 1/sampling_rate))
        faxis_filtered = fftshift(fftfreq(nsamples, 1/sampling_rate))

        spc_raw = fftshift(dB(np.abs(fft(raw, axis=-1))**2))
        spc_envelope = fftshift(dB(np.abs(fft(env, axis=-1))**2))
        spc_filtered = fftshift(dB(np.abs(fft(waveform, axis=-1))**2))
        spc_ssb = fftshift(dB(np.abs(fft(data, axis=-1))**2))

        fig, axes = plt.subplots(ncodes, 1, squeeze=False)
        for ax, x in zip(axes, spc_raw):
            ax[0].plot(faxis_raw, x, c="C0")
        for ax, x in zip(axes, spc_envelope):
            ax[0].plot(faxis_filtered, x, c="C3", ls=":")
        for ax, x in zip(axes, spc_filtered):
            ax[0].plot(faxis_filtered, x, c="C1")
            ax[0].set_ylim(-120)
            ax[0].set_xlim(-50e6, 50e6)
            ax[0].grid()
        for ax, x in zip(axes, spc_ssb):
            ax[0].plot(faxis_filtered, x, c="C6", ls="-")
        fig.tight_layout()
        plt.show()
        return
    
    # Save waveform into a file on RAM.
    trig.tofile(path_waveform_trig, sep="")
    data.tofile(path_waveform_data, sep="")
    print(f"Written waveform for trigger into {path_waveform_trig} {trig.shape}")
    print(f"Written waveform for pulses  into {path_waveform_data} {data.shape}")
    return trig, data


class WaveformHandler:
    def __init__(self, conf: dict):
        self._conf = conf

    def on_get(self, req: Request, res: Response, operation: str):
        if operation == "generate":    
            trig, pulse = generate_waveform(self._conf)
            res.text = json.dumps({
                "trigger": trig.shape,
                "pulse": pulse.shape
            })
            res.status = HTTP_200
        elif operation == "download":
            # not implemented
            res.status = HTTP_400


def main():
    conf = expanduser("~/.rpir/config/rpir.yaml")
    generate_waveform(yaml.safe_load(open(conf)), check_waveform=False)
    