import zmq
import struct


if __name__ == "__main__":
    socket = zmq.Context().socket(zmq.REQ)
    socket.connect("ipc://rpir-api")

    socket.send_string("reset")

    print(socket.recv_string())