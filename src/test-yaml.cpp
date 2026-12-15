#include <yaml-cpp/yaml.h>
#include <zmq.hpp>
#include <iostream>



int main(int argc, char* argv[])
{

    zmq::context_t m_ctx;
    zmq::socket_t m_sock(m_ctx, zmq::socket_type::pub);
    // Socket for messages.
    m_sock.connect("tcp://127.0.0.1:5184");

    YAML::Node config = YAML::LoadFile("test/rprb.yaml");
    std::cout << config["mq"] << std::endl;

    return 0;
}
