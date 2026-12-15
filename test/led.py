from argparse import ArgumentParser
import zmq
import struct


if __name__ == "__main__":
    argp = ArgumentParser()
    argp.add_argument("number", type=int)
    argp.add_argument("operation", type=str, nargs="+")
    args = argp.parse_args()

    context = zmq.Context()
    socket = context.socket(zmq.PUSH)

    socket.connect("ipc://rpir-led")

    assert 0 <= args.number <= 7

    if len(args.operation) == 1:
        args.operation.append("0")
    
    command = []
    for operation, duration in zip(args.operation[::2], args.operation[1::2]):
        if operation == "on":
            operation = "1"
        elif operation == "off":
            operation = "0"
        else:
            raise ValueError("Unknown operation: " + operation)
        print(operation, duration)
        operation = int(operation)
        duration = int(duration)
        command.append(operation)
        command.append(duration)
    
    data = struct.pack("<b" + "i"*len(command), args.number, *command)
    print(data)
    print(len(data))
    socket.send(data)
