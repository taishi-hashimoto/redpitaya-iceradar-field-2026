#ifndef RPIR_LED_THREAD_HPP
#define RPIR_LED_THREAD_HPP

#include <zmq.hpp>
#include <vector>
#include "stoppablethread.hpp"
#include "config.hpp"


namespace rpir {
  
/// @brief LED driver thread.
class led_thread : public stoppable_thread
{
    zmq::context_t ctx;
    zmq::socket_t sock;
    std::vector<std::vector<int8_t> > command;
    std::vector<int16_t> counter;

    virtual void on_each();
    virtual void on_exit();

public:

    led_thread(const rpir::config& conf);
};

} // namespace rpir

#endif
