#include <signal.h>
#include <iostream>
#include <thread>
#include <chrono>
#include "config.hpp"
#include "led.hpp"

rpir::led_operation rpir::led_operation::on(int32_t duration)
{
    return rpir::led_operation{1, duration};
}

rpir::led_operation rpir::led_operation::off(int32_t duration)
{
    return rpir::led_operation{0, duration};
}

rpir::led::led(const rpir::config& conf)
    : ctx()
    , sock(ctx, zmq::socket_type::push)
{
    sock.set(zmq::sockopt::sndhwm, 2048);
    sock.set(zmq::sockopt::immediate, 1);
    sock.set(zmq::sockopt::linger, 0);
    sock.set(zmq::sockopt::sndtimeo, 100);
    sock.connect(conf.mq_led());
}

void rpir::led::on(int8_t led)
{
    auto op = rpir::led_operation::on();
    pattern(led, &op, &op+1);
}

void rpir::led::off(int8_t led)
{
    auto op = rpir::led_operation::off();
    pattern(led, &op, &op+1);
}
