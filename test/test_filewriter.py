# %%
import numpy as np
import matplotlib.pyplot as plt
import struct

# Dump a single raw packet from the filewriter database before running this.
raw = open("/tmp/rpir-filewriter/packet.bin", "rb").read()

# Header
(
    size, microsec, timestamp,
    gnss_timestamp, gnss_microsec,
    gnss_fix, gnss_satellites_in_view, gnss_satellites_in_use,
    gnss_lat, gnss_lon, gnss_alt
) = struct.unpack_from("<Iiqqibbb5xfff", raw)


# %%
data1 = np.frombuffer(raw, count=size, offset=16)
data2 = np.frombuffer(raw, count=size, offset=16 + 8*size)

plt.plot(data1)
plt.plot(data2)
plt.ylim(-100, 4000)
# plt.xlim(0, 5)
# %%
