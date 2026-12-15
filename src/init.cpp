#include <zmq.hpp>
#include <iostream>
#include <string>

#include "init.hpp"
#include "rp.h"

int rpir::init(const rpir::config& conf)
{
    int r;
    if ((r = rp_InitReset(false)) != RP_OK)
    {
        return r;
    }

    zmq::context_t ctx;
    zmq::socket_t sock(ctx, zmq::socket_type::req);
    
    sock.connect(conf["apicontrol"]["mq"].as<std::string>());

    std::string cmd("init");

    zmq::message_t req(cmd.begin(), cmd.end());
    sock.send(req);

    zmq::message_t rep;
    sock.recv(rep);

    std::cout << std::string(reinterpret_cast<char*>(rep.data()), rep.size()) << std::endl;
    return RP_OK;
}
