import json
import yaml
from datetime import datetime
from falcon import Request, Response, HTTP_200, HTTP_400
from os import unlink, symlink
from os.path import dirname, join
from .waveform import generate_waveform
from io import StringIO


class ConfigHandler:
    def __init__(self, path: str):
        self._path = path


    def on_get(self, req: Request, res: Response):
        res.text = open(self._path).read()
        res.status = HTTP_200

    def on_post(self, req: Request, res: Response):
        try:
            file = req.get_param("file")
            text = file.file.read()
            conf = yaml.safe_load(StringIO(text.decode()))
            dest = dirname(self._path)
            path = join(dest, datetime.now().strftime("%Y%m%d%H%M%S.yaml"))
            with open(path, "wb") as f:
                f.write(text)
            unlink(self._path)  # Remove symlink
            symlink(path, self._path)  # symlink to new config
            # Generate waveform
            t0 = datetime.now()
            trig, pulse = generate_waveform(conf)
            t1 = datetime.now()
            res.text = json.dumps({
                "uploaded": conf,
                "waveform": {
                    "trigger": trig.shape,
                    "pulse": pulse.shape,
                },
                "elapsed": (t1 - t0).total_seconds()
            })
            res.status = HTTP_200
        except Exception:
            import traceback
            res.text = traceback.format_exc()
            res.status = HTTP_400
