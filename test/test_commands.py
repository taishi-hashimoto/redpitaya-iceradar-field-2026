# %%
import requests

res = requests.get("http://localhost:8000/config")
conf = res.json()


res = requests.post("http://localhost:8000/config", data=conf)

# %%
