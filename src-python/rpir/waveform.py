"Waveform designing and filtering."
import numpy as np
from typing import Union, List, Tuple
from scipy.signal import kaiserord, firwin, convolve


def parse_code(text: Union[str, List[str]]):
    """Parse code symbols in a text `+`/`-` or `0`/`1`/`2`... into an integer
    code array.
    
    Parameters
    ==========
    text: str or list of str
        Code in a text format.
        If a single str is given, the code set is composed of a single code
        (like Barker code).
        If a list of str is given, the code set is composed of multiple codes
        (like complementary code).
        The format is either the binary phase format (`+/-`, positive or
        negative phase) or arbitrary number of phases (`0, 1, 2, ...`).

    Returns
    =======
    symbols: numpy.ndarray
        n by m code symbols from the input text, where n is the number of codes
        in a codeset, and m is the number of bits in each code.
        In case of the single code set, 1-d integer array is returned (n = 1).
        Otherwise 2-d integer array is returned.
    """
    if isinstance(text, str):  # Single code set like Barker code
        code = list(text)
    else:  # Multiple code set like complementary code
        code = []
        for each in text:
            code.append(list(each))
    code = np.array(code)
    if "+" in code or "-" in code:  # +/-
        symbols = np.zeros_like(code, dtype=int)
        symbols[code == "+"] = 1
    elif all(map(lambda x: x.isdigit(), code.ravel())):  # 0-9
        symbols = code.astype(int)
    else:
        raise NotImplementedError
    return symbols


def encode_psk(
    symbols: np.ndarray,
    number_of_phases: int = None
):
    """Encode symbols with phase-shift keying (PSK).
    
    Parameters
    ==========
    symbols: ndarray of int
        Code symbols.
    number_of_phases: int
        The number of phases in PSK.
        If not specified, it is inferred from the number of unique symbols.

    Returns
    =======
    phase_coded: ndarray of complex
        Phase coded symbols.
    """
    symbols = np.array(symbols)
    if number_of_phases is None:  # Tries to infer.
        number_of_phases = len(set(symbols.ravel()))
    return np.exp(2j * np.pi * symbols / number_of_phases)


def sample_symbols(
    symbols: np.ndarray,
    sampling_rate: float,
    baud_length: float,
):
    """Sample symbols at the specified sampling rate and baud length.
    
    Parameters
    ==========
    symbols: ndarray
        Code symbols.
    sampling_rate: float
        The sampling rate.
    baud_length: gloat
        The baud length (= symbol duration.)

    Returns
    =======
    envelope: ndarray of complex with the size [ncodes, nsamples]
        Sampled envelope. `nsamples` will be `No. symbol bits` x `baud length`
        x `sampling rate`.
    """
    ndims = np.ndim(symbols)
    symbols = np.atleast_2d(symbols)
    ncodes, nbits = symbols.shape
    symbol_size = int(baud_length * sampling_rate)
    nsamples = nbits * symbol_size
    envelope = np.empty((ncodes, nsamples), dtype=complex)
    for ic, code in enumerate(symbols):
        for ib, bit in enumerate(code):
            envelope[ic, ib*symbol_size:(ib+1)*symbol_size] = bit
    if ndims == 1:
        return envelope[0]
    else:
        return envelope


def filter_envelope(
    envelope: np.ndarray,
    window: np.ndarray
):
    """Filter the envelope.
    You need to filter the envelope of the raw waveform to suppress undesirable
    power leakage to the outside of the assigned band.

    Parameters
    ==========
    envelope: ndarray of complex
        Sampled envelope of the raw waveform.
    window: ndarray of float
        Designed filter in time-domain expression.
        Use `design_filter` to generate it, for example.

    Returns
    =======
    filtered_envelope: ndarray of complex
        Filtered envelope.
    """
    if np.ndim(envelope) == 1:
        return convolve(window, envelope)
    else:
        return np.array([convolve(window, x) for x in envelope])


def design_filter(
    sampling_rate: float,
    cutoff_frequency: float,
    transition_width: float,
    suppression_dB: float,
):
    """Design a filter using the Kaiser window.

    Parameters
    ==========
    sampling_rate: float
        The sampling rate in Hz.
    cutoff_frequency: float
        The cut-off frequency in Hz.
    transition_width: float
        The transition width of the filter in Hz.
    suppression_dB: float
        The suppression at the cut-off frequency in dB.
        Should be a positive number, but `scipy.signal.kaiserord` is so kind
        that it takes `abs()`...
    
    Returns
    =======
    window: ndarray of float
        The FIR filter window in time-domain representation.
        Use `filter_envelope()` to apply it.
    """
    numtaps, beta = kaiserord(
        suppression_dB, transition_width/(0.5*sampling_rate))
    return firwin(
        numtaps, cutoff_frequency, window=("kaiser", beta), scale=True,
        fs=sampling_rate)


def carrier_wave(
    shape: Union[int, Tuple[int, int]],
    sampling_rate: float,
    frequency: float,
):
    """Generate the carrier wave.
    
    Parameters
    ==========
    shape: int or (int, int)
        Shape of the carrier wave.
        `nsamples`, or `(ncodes, nsamples)`.
    sampling_rate: float
        The sampling rate.
    frequnecy: float
        Center frequency of the carrier wave.

    Returns
    =======
    carrier: ndarray of the size (..., nsamples)
        The carrier wave.
    """
    *_, nsamples = np.atleast_1d(shape)
    t = np.arange(nsamples) / sampling_rate
    x = np.exp(2j*np.pi*frequency*t)
    carrier = np.empty(shape, dtype=complex)
    carrier[..., :] = x
    return carrier


def dB(x, b=1):
    return 10*np.log10(x / b)
