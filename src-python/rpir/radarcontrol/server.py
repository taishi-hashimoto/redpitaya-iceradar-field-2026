import time
import yaml
import falcon
from wsgiref import simple_server
from threading import Thread
from logging import getLogger

from falcon_multipart.middleware import MultipartMiddleware
from .config import ConfigHandler
from .service import ServiceHandler, ServicesHandler
from .waveform import WaveformHandler
from ..led import LED


class RequestHandler(simple_server.WSGIRequestHandler):
    def log_message(self, format: str, *args) -> None:
        logger = getLogger("falcon-message")
        logger.debug(format % args)

    def log_error(self, format, *args):
        logger = getLogger("falcon-error")
        logger.error(format % args)


class Server:
    def __init__(self, path_yaml: str):
        self._path = path_yaml
        self._conf = yaml.safe_load(open(path_yaml))
        self._thread_rb = None
        self._thread_sp = None
        self._thread_gnss = None
        app = falcon.App(middleware=MultipartMiddleware())

        # Routes.
        app.add_route("/config", ConfigHandler(self._path))
        app.add_route("/service/{operation}/{name}", ServiceHandler())
        app.add_route("/services", ServicesHandler(self._conf))
        app.add_route("/waveform/{operation}", WaveformHandler(self._conf))

        # Server body.
        self._httpd = simple_server.make_server(
            "0.0.0.0", self._conf["radarcontrol"]["port"]["api"], app,
            handler_class=RequestHandler)
        self._thread = Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

        # This will block if apicontrol is off, so commented out ...
        # led = LED(self._conf)
        # led.on(self._conf["led"]["radarcontrol"]["status"])

        while True:
            try:
                time.sleep(1)
            except KeyboardInterrupt:
                break
            except Exception:
                import traceback
                traceback.print_exc()
        # This will block if apicontrol is off, so commented out ...
        # led.off(self._conf["led"]["radarcontrol"]["status"])
