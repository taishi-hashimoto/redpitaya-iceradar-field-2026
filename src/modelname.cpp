#include <zmq.hpp>
#include <iostream>
#include <string>
#include "modelname.hpp"

std::string rpir::get_model_name(const rpir::config& conf)
{
    zmq::context_t ctx;
    zmq::socket_t sock(ctx, zmq::socket_type::req);
    sock.set(zmq::sockopt::sndtimeo, 100);
    sock.set(zmq::sockopt::rcvtimeo, 100);
    sock.set(zmq::sockopt::linger, 0);
    
    sock.connect(conf["apicontrol"]["mq"].as<std::string>());

    std::string cmd("model");

    zmq::message_t req(cmd.begin(), cmd.end());
    if (!sock.send(req, zmq::send_flags::none))
    {
        return "";
    }

    zmq::message_t rep;
    if (!sock.recv(rep, zmq::recv_flags::none))
    {
        return "";
    }

    return std::string(reinterpret_cast<char*>(rep.data()), rep.size());
}
