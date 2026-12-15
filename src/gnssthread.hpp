#ifndef RPIR_GNSS_THREAD_HPP
#define RPIR_GNSS_THREAD_HPP

#include <mutex>
#include <zmq.hpp>
#include "stoppablethread.hpp"
#include "config.hpp"


namespace rpir {

struct gnss_data
{
    int64_t timestamp;
    int32_t microsec;
    uint8_t fix;
    uint8_t satellites_in_view;
    uint8_t satellites_in_use;
    uint8_t reserved;
    int32_t reserved2;
    float lat;
    float lon;
    float alt;
};


class gnss_thread : public stoppable_thread
{
    const config& m_conf;
    zmq::context_t m_ctx;
    zmq::socket_t m_sock;
    std::mutex m_mtx;
    gnss_data m_data;

public:

    gnss_thread(const config& conf);

    virtual void on_each();

    gnss_data get();
};

}  // namespace rpir


#endif