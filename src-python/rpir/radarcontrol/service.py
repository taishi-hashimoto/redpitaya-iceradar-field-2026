import json
from falcon import Request, Response, HTTP_200, HTTP_400
import subprocess


SERVICES = [
    "rpir-apicontrol",
    "gpsd",
    "rpir-gnss",
    "rpir-signalprocessor",
    "rpir-filewriter",
    "rpir-ringbuffer",
    "rpir-trxringbuffer",
]


class ServiceHandler:
    def __init__(self):
        pass

    def on_get(self, req: Request, res: Response, operation: str, name: str):
        result = subprocess.run(["systemctl", operation, name], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode != 0:
            res.text = result.stderr
            res.status = HTTP_400
        else:
            res.text = result.stdout
            res.status = HTTP_200


class ServicesHandler:
    def __init__(self, conf: dict):
        pass

    def on_get(self, req: Request, res: Response):
        result = {}
        error = False
        for service in SERVICES:
            status = subprocess.run(["systemctl", "status", service], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if status.returncode != 0:
                error = True
                result[service] = 400
            else:
                result[service] = 200
        res.text = json.dumps(result)
        if error:
            res.status = HTTP_400
        else:
            res.status = HTTP_200
