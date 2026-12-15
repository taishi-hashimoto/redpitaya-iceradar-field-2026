#ifndef RPIR_LED_HPP
#define RPIR_LED_HPP

#include <zmq.hpp>
#include <vector>
#include "config.hpp"

namespace rpir {

struct led_operation
{
    int32_t operation;  // on = 1, off = 0
    int32_t duration;  // ms

    static led_operation on(int32_t duration = 0);
    static led_operation off(int32_t duration = 0);
};

/// @brief LED request
class led
{
    zmq::context_t ctx;
    zmq::socket_t sock;

public:

    led(const rpir::config& conf);

    /// @brief LED pattern.
    /// @param number LED number 0-7.
    template<class Iter>
    void pattern(int8_t number, Iter beg, Iter end)
    {
        std::vector<led_operation> command(beg, end);
        zmq::message_t msg(sizeof(int8_t) + sizeof(led_operation)*command.size());
        *reinterpret_cast<int8_t*>(msg.data()) = number;
        auto dest = reinterpret_cast<led_operation*>(reinterpret_cast<char*>(msg.data()) + sizeof(int8_t));
        std::copy(command.begin(), command.end(), dest);
        sock.send(msg, zmq::send_flags::dontwait);
    }

    /// @brief Turn on the specified LED.
    /// @param number LED number 0-7.
    void on(int8_t number);

    /// @brief Turn off the specified LED.
    /// @param number LED number 0-7.
    void off(int8_t number);
};
}

#endif
