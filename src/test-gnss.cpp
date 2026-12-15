#include <zmq.hpp>
#include <iostream>
#include <thread>
#include <chrono>


struct gnss_packet
{
    int64_t timestamp;
    int32_t microsec;
    uint8_t fix;
    uint8_t satellites_in_view;
    uint8_t satellites_in_use;
    uint8_t reserved;
    float lat;
    float lon;
    float alt;
};


int main()
{
    zmq::context_t m_ctx;
    zmq::socket_t m_sock(m_ctx, zmq::socket_type::sub);
    m_sock.set(zmq::sockopt::subscribe, "");
    m_sock.connect("ipc://rpir-gnss");

    while (true)
    {
        zmq::message_t msg;
        if (!m_sock.recv(msg, zmq::recv_flags::dontwait))
        {
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
            continue;
        }

        auto data = reinterpret_cast<gnss_packet*>(msg.data());
        std::cout << (int)data->fix << ", " << (int)data->satellites_in_view << ", " << (int)data->satellites_in_use << ", " << data->timestamp << ", " << data->microsec << ", " << data->lat << ", " << data->lon << ", " << data->alt << std::endl;
    }
}
