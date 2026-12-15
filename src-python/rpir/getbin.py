import site
from os.path import join, isfile


def get_bin(name: str):
    "Get binary file path installed by `include` section in `pyproject.toml`."
    print(site.getsitepackages())
    for site_packages in site.getsitepackages():
        path = join(site_packages, name)
        if isfile(path):
            return path
