"Client application of radar controller."
import yaml
import tkinter as tk
from tkinter.filedialog import askopenfilename
from tkinter.simpledialog import Dialog
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
from matplotlib.dates import date2num, DateFormatter
from matplotlib.colors import Normalize
from matplotlib.backends.backend_tkagg import (
    FigureCanvasTkAgg, NavigationToolbar2Tk
)
import requests
from requests.adapters import HTTPAdapter, Retry
import time
from typing import List, Tuple, Union
from importlib.metadata import version
from threading import Thread
from os.path import expanduser, join, basename
from os import makedirs
import zmq
from queue import Queue, Empty
import numpy as np
import pandas as pd
import math
import struct
from datetime import datetime, timedelta
from collections import deque
from rpir.gethostip import get_host_ip
import subprocess


SLEEP_TIME = 0.5
RELOAD_INTERVAL = 1

GREY = "#808080"
RED = "#FF0000"
GREEN = "#00FF00"
speed_of_light = 299792458

CONFIG_ROOT = expanduser("~/.rpir/config")


class Client(tk.Frame):
    def __init__(self, path_yaml: str, root=None, host: str = None):
        print("Starting radarcontrol (ver.{})".format(version("rpir")))
        # Prepare window if not created.
        if root is None:
            root = tk.Tk()
        self._root = root
        super().__init__(self._root)
        self._root.protocol("WM_DELETE_WINDOW", self._close_window)
        # Load configuration.
        self._conf = yaml.safe_load(open(path_yaml))
        if host is None:
            host = get_host_ip(self.conf["radarcontrol"]["hosts"])
        self._host = host
        self._s = requests.Session()
        retries = Retry(
            total=10,
            backoff_factor=0.1,
            status_forcelist=[500, 502, 503, 504])
        self._s.mount("http://", HTTPAdapter(max_retries=retries))

        # Generate window layout.
        self._generate_panels()

        self._anim = None
        self._start_filewriter()

        self._artists = []
        self._quicklook_initialized = False

        # Start the program.
        print("Starting main loop")
        try:
            self.mainloop()
        except KeyboardInterrupt:
            pass

    @property
    def root(self) -> tk.Tk:
        return self._root

    @property
    def conf(self) -> dict:
        return self._conf

    @property
    def host(self) -> str:
        return self._host

    @property
    def port_api(self) -> int:
        return self.conf["radarcontrol"]["port"]["api"]

    @property
    def session(self) -> requests.Session:
        return self._s

    def _generate_panels(self):
        self._root.title("rpir-radarcontrol")
        # Matplotlib graph panel.
        frame_mpl = tk.Frame(self._root)
        gs = GridSpec(2, 2, height_ratios=(1, 5))
        self._fig = plt.figure()
        self._axes = [
            self._fig.add_subplot(gs[0, 0]),
            self._fig.add_subplot(gs[0, 1]),
            self._fig.add_subplot(gs[1, :])
        ]
        fig_canvas = FigureCanvasTkAgg(self._fig, frame_mpl)
        self._toolbar = NavigationToolbar2Tk(fig_canvas, frame_mpl)
        fig_canvas.draw()
        fig_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self._canvas = fig_canvas
        frame_mpl.pack(side=tk.LEFT)

        # Right panel.
        frame_right = tk.Frame(self._root)
        # control panel
        frame_control = tk.Frame(frame_right)
        tk.Button(
            frame_control, text="Power Off", command=self._power_off
        ).grid(row=0, column=0, columnspan=2, rowspan=2)
        tk.Label(
            frame_control, text="Config"
        ).grid(row=2, column=0, columnspan=2)
        tk.Button(
            frame_control, text="Upload", command=self._upload_config
        ).grid(row=3, column=0)
        tk.Button(
            frame_control, text="Download", command=self._download_config
        ).grid(row=3, column=1)
        tk.Label(frame_control, text="Packet Receiver").grid(row=4, column=0, columnspan=2)
        self._label_filerecv = tk.Label(frame_control, text="●")
        self._label_filerecv.configure(foreground=GREY)
        self._label_filerecv.grid(row=5, column=0)
        tk.Button(
            frame_control, text="On/Off",
            command=self._toggle_filerecv,
            anchor=tk.W
        ).grid(row=5, column=1, sticky=tk.EW)
        # Separator

        # Services list.
        frame_service = tk.Frame(frame_right)
        tk.Label(frame_service, text="Service").pack()
        frame_service_list = tk.Frame(frame_service)

        # GNSS Status
        self._gnss = frame_gnss = GnssFrame(self._root)

        self._services: List['ServiceEntry'] = []
        for i, name in enumerate([
            ("rpir-apicontrol", "1. API control"),
            ("gpsd", "2. GNSS"),
            ("rpir-signalprocessor", "3. Signal Processor"),
            ("rpir-filewriter", "4. Database Writer"),
            ("rpir-ringbuffer", "5a. Rx w/ Ohio"),
            ("rpir-trxringbuffer", "5b. Tx/Rx"),
        ]):
            while True:
                try:
                    e = ServiceEntry(self, frame_service_list, i, name)
                    self._services.append(e)
                except Exception:
                    continue
                finally:
                    break
        frame_service_list.grid_columnconfigure(1, weight=1)
        frame_service_list.pack()
        frame_service.pack(side=tk.BOTTOM)
        frame_gnss.pack(side=tk.BOTTOM)
        frame_control.pack(side=tk.TOP)
        frame_right.pack(side=tk.RIGHT)

        # Start service reloading thread.
        Thread(target=self._reload, daemon=True).start()
        
    def is_filerecv_active(self):
        return subprocess.run("systemctl --user is-active rpir-filerecv", shell=True, check=False).returncode == 0
    
    def update_filerecv_status(self):
        try:
            if not self.is_filerecv_active():
                self._label_filerecv.configure(foreground=RED)
            else:
                self._label_filerecv.configure(foreground=GREEN)
        except Exception:
            self._label_filerecv.configure(foreground=RED)
            import traceback
            traceback.print_exc()

    def _toggle_filerecv(self):
        # Check if the service is active.
        self._label_filerecv.configure(foreground=GREY)
        if self.is_filerecv_active():
            subprocess.run("systemctl --user stop rpir-filerecv", shell=True, check=True)
            
        else:
            subprocess.run("systemctl --user start rpir-filerecv", shell=True, check=True)
            
        time.sleep(0.1)
        
        self.update_filerecv_status()
        
    def _start_filewriter(self):
        q = Queue()

        # Start writer thread.
        def writer():
            # Filewriter/quicklook settings.
            directory = expanduser(
                self._conf["radarcontrol"]["filewriter"]["directory"])
            write = self._conf["radarcontrol"]["filewriter"]["write"]
            if write:
                makedirs(directory, exist_ok=True)
            context = zmq.Context()
            socket = context.socket(zmq.SUB)
            socket.setsockopt(zmq.SUBSCRIBE, b"")
            mq = self._conf["filerecv"].get("mq", "ipc:///tmp/rpir-file")
            socket.connect(mq)

            print("Connected to {}".format(mq))
            t = []
            while True:
                raw = socket.recv()
                fmt = "<IIfiqqibbb5xfff"
                # Header
                (
                    decimation, size, base_clock,
                    microsec, timestamp,
                    gnss_timestamp, gnss_microsec,
                    gnss_fix, gnss_satellites_in_view, gnss_satellites_in_use,
                    gnss_lat, gnss_lon, gnss_alt
                ) = struct.unpack_from(fmt, raw)
                offset = struct.calcsize(fmt)
                # data1
                data1 = np.frombuffer(raw, count=size, offset=offset, dtype=np.float64)
                # data2
                data2 = np.frombuffer(raw, count=size, offset=offset + 8 * size, dtype=np.float64)
                # datetime
                dt = datetime.utcfromtimestamp(timestamp + microsec * 1e-6)
                dt_gnss = datetime.utcfromtimestamp(
                    gnss_timestamp + gnss_microsec * 1e-6)
                head = {
                    "dt": dt,
                    "base_clock": base_clock,
                    "decimation": decimation,
                    "sampling_rate": base_clock / decimation,
                    # "ch1": data1,
                    # "ch2": data2,
                    "gnss": {
                        "dt": dt_gnss,
                        "fix": gnss_fix != 0,
                        "satellites_in_view": gnss_satellites_in_view,
                        "satellites_in_use": gnss_satellites_in_use,
                        "latitude": gnss_lat,
                        "longitude": gnss_lon,
                        "altitude": gnss_alt
                    }
                }
                
                print(head)

                q.put((head, data1, data2))

                if write:
                    path = join(directory, dt.strftime("%Y%m%d.%H%M%S.%f.bin"))

                    with open(path, "wb") as f:
                        f.write(raw)

                t.append(dt)
                if dt - t[0] > timedelta(seconds=2):
                    diff = [
                        (a - b).total_seconds() * 1e3
                        for a, b in zip(t[1:], t[:-1])]
                    mean = np.mean(diff)
                    max = np.max(diff)
                    min = np.min(diff)
                    std = np.std(diff)
                    t.clear()
                    print((
                        "min = {:.2f} ms, max = {:.2f} ms, mean = {:.2f} ms, "
                        "stdev = {:.2f} ms"
                    ).format(min, max, mean, std))

        Thread(target=writer, daemon=True).start()

        def setup_quicklook_ui():
            duration = timedelta(**self._conf["radarcontrol"]["quicklook"]["duration"])
            resolution = timedelta(**self._conf["radarcontrol"]["quicklook"]["resolution"])
            nave = self._conf["radarcontrol"]["quicklook"]["average"]

            daxis = deque()
            data  = deque()

            def drain_queue_and_redraw():
                updated = False
                try:
                    while True:
                        head, data1, data2 = q.get_nowait()
                        t0 = time.monotonic()
                        sampling_rate = head["sampling_rate"]
                        taxis = np.arange(len(data1))[::nave] / sampling_rate * 1e6  # us
                        if not self._quicklook_initialized:
                            fig = self._fig
                            ax1, ax2, ax3 = self._axes
                            ch1, = ax1.plot(taxis, np.zeros_like(taxis))
                            ch2, = ax2.plot(taxis, np.zeros_like(taxis))
                            rg = ax3.imshow(
                                np.zeros_like(taxis).reshape(-1, 1),
                                origin="upper", aspect="auto", animated=True,
                                vmin=-500, vmax=500, cmap="seismic",
                                extent=[*date2num([datetime.now() - duration, datetime.now()]),
                                        taxis[-1], taxis[0]]
                            )
                            ax1.xaxis.set_major_formatter("{x:.0f} us")
                            ax2.xaxis.set_major_formatter("{x:.0f} us")
                            ax3.xaxis.axis_date()
                            ax3.yaxis.set_major_formatter("{x:.0f} us")
                            ax3.xaxis.set_major_formatter(DateFormatter("%H:%M"))
                            title = fig.suptitle("")
                            fig.tight_layout()
                            self._artists = [ch1, ch2, rg, title]
                            self._quicklook_initialized = True

                        dt = head["dt"]
                        if head["gnss"]["fix"]:
                            dt = head["gnss"]["dt"]

                        self._gnss.set_fix(
                            head["gnss"]["fix"],
                            head["gnss"]["satellites_in_use"],
                            head["gnss"]["satellites_in_view"],
                        )
                        self._gnss.set_data(
                            head["gnss"]["dt"],
                            head["gnss"]["latitude"],
                            head["gnss"]["longitude"],
                            head["gnss"]["altitude"]
                        )

                        kernel = [1 / nave] * nave
                        data1 = np.convolve(data1, kernel, mode="same")[::nave]
                        data2 = np.convolve(data2, kernel, mode="same")[::nave]

                        daxis.append(dt)
                        data.append(data2)
                        dt_origin = dt - duration
                        while daxis and daxis[0] < dt_origin:
                            daxis.popleft()
                            data.popleft()
                        daxis.appendleft(dt_origin)
                        data.appendleft(np.full_like(data2, np.nan))

                        df = pd.DataFrame(data, index=daxis, columns=taxis)
                        matrix = df.resample(resolution, origin=dt_origin).mean().ffill(limit=2)

                        ax1, ax2, ax3 = self._axes
                        ch1, ch2, rg, title = self._artists
                        title = self._fig.suptitle(dt.strftime("%Y/%m/%d %H:%M:%S"))
                        ch1.set_data(taxis, data1)
                        ch2.set_data(taxis, data2)
                        rg.set_data(np.transpose(matrix.values))
                        rg.set_extent([*date2num([daxis[0], daxis[-1]]), taxis[-1], taxis[0]])
                        title.set_text(dt.strftime("%Y/%m/%d %H:%M:%S"))

                        data1lim = float(np.max(np.abs(data1)) or 1.0)
                        data2lim = float(np.max(np.abs(data2)) or 1.0)
                        ax1.set_ylim(-data1lim, data1lim)
                        ax2.set_ylim(-data2lim, data2lim)
                        rg.set_norm(Normalize(-data2lim, data2lim))

                        updated = True
                        q.task_done()
                        print(time.monotonic() - t0, "s to process one frame")
                except Empty:
                    pass

                if updated:
                    self._canvas.draw_idle()

                self.root.after(50, drain_queue_and_redraw)

            drain_queue_and_redraw()

        setup_quicklook_ui()

    def _close_window(self):
        self._root.quit()
        self._root.destroy()

    def _reload(self):
        url = f"http://{self.host}:{self.port_api}/services"
        while True:
            res = self.session.get(url)
            status: dict = res.json()
            for service in self._services:
                name = service._name
                try:
                    if status[name] == 200:
                        service.set_green()
                    else:
                        service.set_red()
                except Exception:
                    pass
            # filerecv
            self.update_filerecv_status()
            time.sleep(RELOAD_INTERVAL)

    def _upload_config(self):
        path = askopenfilename(
            filetypes=[("Configuration files", "*.yaml")],
            initialdir=CONFIG_ROOT)
        if path:
            self._conf = yaml.safe_load(open(path))
            response = self.session.post(
                f"http://{self.host}:{self.port_api}/config",
                files={"file": (basename(path), open(path).read())})
            print(response.json())
            return response.status_code == 200
        else:
            raise ValueError(f"Wrong file path: '{path}'")

    def _power_off(self):
        response = self.session.get(
            f"http://{self.host}:{self.port_api}/service/poweroff/-l")
        if response.status_code != 200:
            print(response.text)

    class HostPortDialog(Dialog):
        def __init__(self, root, host, port):
            self._host = str(host)
            self._port = str(port)
            super().__init__(root, title="Host/Port")

        def body(self, master):
            self.host = tk.StringVar()
            self.port = tk.StringVar()
            label_host = tk.Label(master, text="Host:")
            label_host.grid(row=0, column=0)
            host = tk.Entry(master, textvariable=self.host)
            host.insert(0, str(self._host))
            host.grid(row=0, column=1)
            label_port = tk.Label(master, text="Port:")
            label_port.grid(row=1, column=0)
            port = tk.Entry(master, textvariable=self.port)
            port.insert(0, str(self._port))
            port.grid(row=1, column=1)

        def validate(self) -> bool:
            if not self.host.get():
                return False
            if not self.port.get():
                return False
            try:
                int(self.port.get())
            except Exception:
                return False
            return True

        def apply(self) -> None:
            self.result = self.host.get(), self.port.get()

    def _download_config(self):
        host, port_api = self.HostPortDialog(self, self.host, self.port_api).result

        response = self.session.get(
            f"http://{host}:{port_api}/config")
        path = join(CONFIG_ROOT, "rpir.yaml")
        with open(path, "w") as f:
            f.write(response.text)
        self._conf = yaml.safe_load(open(path))
        print(self._conf)
        return response.status_code == 200


class ServiceEntry:
    def __init__(
        self,
        client: 'Client',
        frame,
        i: int,
        name: Union[str, Tuple[str, str]]
    ) -> None:
        if not isinstance(name, str):
            name, text = name
        else:
            text = name
        self._client = client
        self._name = name

        self._label = tk.Label(frame, text="●", foreground=GREY)
        self._button = tk.Button(
            frame, text=text,
            anchor=tk.W,
            command=self._toggle)

        self._label.grid(row=i, column=0)
        self._button.grid(row=i, column=1, sticky=tk.EW)

    @property
    def client(self) -> 'Client':
        return self._client

    @property
    def host(self) -> str:
        return self.client.host

    @property
    def port(self) -> int:
        return self.client.port_api

    @property
    def url_start(self) -> str:
        return f"http://{self.host}:{self.port}/service/start/{self._name}"

    @property
    def url_stop(self) -> str:
        return f"http://{self.host}:{self.port}/service/stop/{self._name}"

    @property
    def url_status(self) -> str:
        return f"http://{self.host}:{self.port}/service/status/{self._name}"

    def _toggle(self):
        running = self._label.cget("foreground") == GREEN
        self._label.configure(foreground=GREY)
        if running:
            response = self.client.session.get(self.url_stop)
            assert response.status_code == 200
            self.set_red()
        else:
            response = self.client.session.get(self.url_start)
            assert response.status_code == 200
            self.set_green()

    def set_green(self):
        self._label.configure(foreground=GREEN)

    def set_red(self):
        self._label.configure(foreground=RED)

    def reload(self):
        response = self.client.session.get(
            self.url_status,
            timeout=10)
        running = response.status_code == 200
        if running:
            self.set_green()
        else:
            self.set_red()
        return running


class GnssFrame(tk.Frame):
    def __init__(self, master):
        super().__init__(master=master)

        self._fix = tk.Frame(self)
        self._fix_indicator = tk.Label(
            master=self._fix, text="●", foreground=GREY)
        self._fix_indicator.pack(side=tk.LEFT)
        self._sat_count = tk.Label(master=self._fix, text="")
        self._sat_count.pack(side=tk.RIGHT)
        tk.Label(master=self._fix, text="GNSS").pack(side=tk.RIGHT)

        self._dt = tk.Label(master=self, text="")
        self._lat = tk.Label(master=self, text="")
        self._lon = tk.Label(master=self, text="")
        self._alt = tk.Label(master=self, text="")

        self._fix.pack()
        self._dt.pack()
        self._lat.pack()
        self._lon.pack()
        self._alt.pack()

    def set_fix(self, on, in_use, in_view):
        try:
            self._fix_indicator.configure(foreground=GREEN if on else RED)
            self._sat_count.configure(text=f"[{in_use}/{in_view}]")
        except Exception:
            pass

    def set_data(self, dt, lat, lon, alt):
        self._dt.configure(text=dt.strftime("%Y/%m/%d %H:%M:%S"))
        self._lat.configure(text=f"{lat:.3f}°")
        self._lon.configure(text=f"{lon:.3f}°")
        self._alt.configure(text=f"{alt:.3f} m")
