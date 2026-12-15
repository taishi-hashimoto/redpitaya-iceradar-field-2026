#include "gnssthread.hpp"
#include "zmq.hpp"


rpir::gnss_thread::gnss_thread(const rpir::config& conf)
    : m_conf(conf)
    , m_ctx()
    , m_sock(m_ctx, zmq::socket_type::sub)
    , m_mtx()
    , m_data()
{
    m_sock.set(zmq::sockopt::subscribe, "");
    m_sock.connect(m_conf.mq_gnss());
}


void rpir::gnss_thread::on_each()
{
    // Receive block index from ringbuffer.
    zmq::message_t recv;
    if (!m_sock.recv(recv, zmq::recv_flags::dontwait))
    {
        // Wait for a while.
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
        return;
    }
    {
        std::lock_guard<std::mutex> lock(m_mtx);
        m_data = *reinterpret_cast<const gnss_data*>(recv.data());
    }
}

rpir::gnss_data rpir::gnss_thread::get()
{
    std::lock_guard<std::mutex> lock(m_mtx);
    return m_data;
}
