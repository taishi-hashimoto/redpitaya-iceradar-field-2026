# %%
import numpy as np
from numpy.fft import fftfreq, fftshift, fft
import matplotlib.pyplot as plt
from rpir.waveform import (
    parse_code, encode_psk, sample_symbols, filter_envelope, design_filter,
    baseband_signal, dB
)


frequency = 7e6
sampling_rate = 250e6
baud_length = 1 / frequency

cutoff_frequnecy = 5e6  # Hz
transition_width = 20e6  # Hz
suppression_dB = 60  # dB

# code = "+++++--++-+-+"
code = ["11101101111000101110110100011101", "11101101111000100001001011100010"]
# code = "+"

symbols = encode_psk(parse_code(code), 2)
raw = sample_symbols(symbols, sampling_rate, baud_length)

w = design_filter(sampling_rate, cutoff_frequnecy, transition_width, suppression_dB)

# w = gaussian(51, std=6)
envelope = filter_envelope(raw, w)

baseband = baseband_signal(np.shape(envelope), sampling_rate, frequency)
waveform = baseband * envelope

# %%

raw, envelope, waveform = np.atleast_2d(raw, envelope, waveform)
ncodes, nsamples_raw = np.shape(raw)

_, nsamples = np.shape(waveform)

taxis_raw = np.arange(nsamples_raw) / sampling_rate
taxis_filtered = np.arange(nsamples) / sampling_rate - len(w) / 2 / sampling_rate

fig, axes = plt.subplots(ncodes, 1, squeeze=False)
for ax, x in zip(axes, raw):
    ax[0].plot(taxis_raw, x.real, c="C0")
    ax[0].plot(taxis_raw, x.imag, c="C0", ls=":")
for ax, x in zip(axes, waveform):
    ax[0].plot(taxis_filtered, x.real, ls="-", c="C1", alpha=0.5)
    ax[0].plot(taxis_filtered, x.imag, ls="-", c="C2", alpha=0.3)
for ax, x in zip(axes, envelope):
    ax[0].plot(taxis_filtered, x, ls=":", c="C3")
fig.tight_layout()

# %%

faxis_raw = fftshift(fftfreq(nsamples_raw, 1/sampling_rate))
faxis_filtered = fftshift(fftfreq(nsamples, 1/sampling_rate))

spc_raw = fftshift(dB(np.abs(fft(raw, axis=-1))**2))
spc_envelope = fftshift(dB(np.abs(fft(envelope, axis=-1))**2))
spc_filtered = fftshift(dB(np.abs(fft(waveform, axis=-1))**2))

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
fig.tight_layout()
# %%

