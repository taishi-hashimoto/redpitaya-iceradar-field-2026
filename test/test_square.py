# %%
import numpy as np
import matplotlib.pyplot as plt
import subprocess
from os.path import join, dirname

path = "/tmp/rpir-waveform-square.bin"
frequency = 4e3
rise_time = 40
fall_time = 0

result = subprocess.run([
    join(dirname(__file__), "..", "bin/test-square"),
    str(frequency), str(rise_time), str(fall_time), path],
    capture_output=True, check=True)
y = np.fromfile(path, dtype=np.float32)
t =  np.arange(y.size) / frequency

plt.plot(t, y)
plt.tight_layout()
# plt.show()
# %%
