# Red Pitaya Ice Radar

> [!WARNING]
> **For trusted, isolated instrument networks only.**
> The control server listens on all interfaces and does not authenticate clients.
> With the supplied systemd unit it runs as root, and anyone who can reach the
> control interface can invoke privileged systemd operations on the board.
> Do not expose the control or data-transfer services to the Internet, shared
> networks, or untrusted devices.

Acquisition and recording software for an ice-penetrating radar receiver built
around a Red Pitaya. The receive-only mode can record echoes from an existing
impulse transmitter without modifying that transmitter.

In the receive-only field configuration, a STEMlab 125-14 triggers on the
positive threshold crossing of the direct arrival on CH1, and CH2 carries the
signal used for basal-echo analysis. The receive-only code also supports a
SIGNALlab 250-12 configuration that uses the external trigger input instead of
CH1.

## Data flow

| Component | Role |
| --- | --- |
| [`ringbuffer`](src/ringbuffer.cpp) | Acquires both ADC channels on each trigger and places the samples in a shared-memory ring buffer. |
| [`signalprocessor`](src/signalprocessor.cpp) | Reads the ring buffer, stacks successive traces, and sends packets containing both channels and GNSS information. |
| [`gnss`](src-python/rpir/scripts/gnss.py) | Reads position and time from the local `gpsd` service and publishes them over ZeroMQ. |
| [`filewriter`](src-python/rpir/scripts/filewriter.py) | Stores packets in an on-device SQLite database and sends them to the controller computer over ZeroMQ. |
| [`filerecv`](src-python/rpir/scripts/filerecv.py) | Receives packets on the controller computer, sends acknowledgments, and writes a separate SQLite database for inspection and export. |
| [`radarcontrol`](src-python/rpir/scripts/radarcontrol.py) | Provides a control server on the board and a graphical client on the controller computer. |

## Build and install

Build the native programs on a Linux Red Pitaya system with the Red Pitaya C
API headers and libraries installed in `/opt/redpitaya` as expected by the
[Makefile](makefile). The SDK and prebuilt executables are not included.

On an apt-based image, install the equivalent of:

```sh
sudo apt update
sudo apt install build-essential libyaml-cpp-dev libzmq3-dev cppzmq-dev \
    libi2c-dev libsocketcan-dev python3-venv
```

Install `gpsd` and `gpsd-clients` on the board if using GNSS. Configure
`gpsd` for the actual receiver (serial device or TCP source) and check that
it has a fix with `gpsmon`. On the controller computer, install the OS
Tkinter package (typically `python3-tk`) if using the GUI.

From the repository root, build the native programs on the board:

```sh
make
sudo install -m 0755 bin/apicontrol bin/ringbuffer bin/trxringbuffer bin/signalprocessor /usr/local/bin/
```

Install the Python commands on both the board and the controller computer.
Python dependencies and supported versions are declared in
[`pyproject.toml`](pyproject.toml).

```sh
python3 -m venv ~/.rpir/venv
. ~/.rpir/venv/bin/activate
python -m pip install .
```

The board must be able to load the Red Pitaya libraries at runtime. If the
device image does not already configure this, include `/opt/redpitaya/lib`
in the runtime library search path.

## Configure and run

Start with [`config/rpir.yaml`](config/rpir.yaml). This is an example, not a
record of the settings used for a particular survey. Copy it to
`~/.rpir/config/rpir.yaml` for the account running the programs, or pass an
explicit path where the command supports it. If you use the provided root-run
board units, set up the configuration and database paths for that account.
Create the database parent directories before starting acquisition.

- On the board, check `ringbuffer.decimation`, `ringbuffer.nsamples`,
  `ringbuffer.trigger.level` and `signalprocessor.nave` for the actual
  board and survey. Set `filewriter.database` to a writable location. The
  waveform generator and `trxringbuffer` are not needed for receive-only
  operation.
- On the controller, set `radarcontrol.hosts` to the board's hostname or IP,
  and set `filerecv.database` to a writable location. Match `filerecv.raw_port`
  and `filerecv.ack_port` to the ports in the board's `filewriter.mq` and
  `filewriter.ack_mq` settings.
- For systemd operation, use the [unit templates](services/). Set
  `ExecStart` to the absolute paths of the installed Python entry points
  before loading the units. Board units are system units; the controller's
  `rpir-filerecv.service` is a user unit. Start `rpir-radarcontrol.service`
  on the board, then run `rpir-radarcontrol --host BOARD_IP` on the controller
  to manage acquisition. Select the receive-only ring buffer for an external
  impulse transmitter.

## Inspect and export

On the controller, give `rpir-quicklook` the SQLite database written by
`rpir-filerecv`. It can plot the recorded channels or export CSVs for external
analysis.

```sh
rpir-quicklook ~/.rpir/data.sqlite3
rpir-quicklook ~/.rpir/data.sqlite3 --csv --directory exports
```

For development without Red Pitaya hardware, the
[`rpir-ringbuffer-dummy`](src-python/rpir/scripts/dummyringbuffer.py) and
[`rpir-gnss-dummy`](src-python/rpir/scripts/dummygnss.py) entry points provide
synthetic inputs. The Linux target `make bin/signalprocessor` builds the
processor without linking the Red Pitaya SDK. Use a separate test
configuration with its own shared-memory names, sockets, and database paths
rather than running the dummy inputs alongside an acquisition.

## License

The project source code is available under the [MIT License](LICENSE).
External dependencies, including the Red Pitaya SDK, retain their own terms.
