#include <algorithm>
#include <iostream>
#include "rp.h"
#include "ledthread.hpp"
#include "led.hpp"


rpir::led_thread::led_thread(const rpir::config& conf)
    : ctx()
    , sock(ctx, zmq::socket_type::pull)
    , command(8)
    , counter(8)
{
    sock.bind(conf.mq_led());
}

void rpir::led_thread::on_each()
{
    zmq::message_t recv;
    if (sock.recv(recv, zmq::recv_flags::dontwait))
    {
        size_t led_num = *reinterpret_cast<int8_t*>(recv.data());
        auto cmd = reinterpret_cast<led_operation*>(recv.data() + sizeof(int8_t));
        auto ncmd = (recv.size() - sizeof(int8_t)) / sizeof(led_operation);
        std::vector<int8_t> current;
        if (ncmd == 1)  // Just on or off.
        {
            current.push_back(cmd[0].operation);
            // Immediately operates on that LED, and duration is ignored.
            // rp_DpinSetState(static_cast<rp_dpin_t>(led_num), static_cast<rp_pinState_t>(cmd[0].operation));
            // std::cout << "Single: " << led_num << ", " << cmd[0].operation << std::endl;
        }
        else
        {
            int32_t prev = -1;
            for (size_t i = 0; i < ncmd; ++i)
            {
                auto op = cmd[i].operation;
                auto dt = cmd[i].duration;
                for (size_t j = 0; j < dt; ++j)
                {
                    current.push_back(op != prev ? op : -1);
                    prev = op;
                }
            }
            // std::cout << "Command: ";
            // for (size_t i = 0; i < command[led_num].size(); ++i)
            // {
            //     auto n = static_cast<int>(command[led_num][i]);
            //     if (n == -1)
            //     {
            //         std::cout << " ";
            //     }
            //     else
            //     {
            //         std::cout << n;
            //     }
            // }
            // std::cout << std::endl;
        }
        // Check if size and contents are the same.
        if (current.size() == command[led_num].size() && std::equal(std::begin(current), std::end(current), std::begin(command[led_num])))
        {
            return;  // No need to update command, skipping.
        }
        // Now we confirmed that this is a new command.
        if (ncmd == 1)  // Just on or off.
        {
            // Immediately operates on that LED, and duration is ignored.
            rp_DpinSetState(static_cast<rp_dpin_t>(led_num), static_cast<rp_pinState_t>(cmd[0].operation));
        }

        // Update command and counter.
        command[led_num] = current;
        counter[led_num] = 0;
        
        // std::cout << "[" << led_num << "] ";
        // for (int i = 0; i < ncmd; ++i)
        // {
        //     std::cout << (cmd[i].operation ? "+" : "-") << cmd[i].duration << " ";
        // }
        // std::cout << std::endl;

        return;
    }
    for (size_t i = 0; i < 8; ++i)
    {
        if (command[i].size() > 1 && command[i][counter[i]] != -1)
        {
            rp_DpinSetState(static_cast<rp_dpin_t>(i), static_cast<rp_pinState_t>(command[i][counter[i]]));
        }
        if (command[i].size() - 1 == counter[i])
        {
            counter[i] = 0;
        }
        else
        {
            ++counter[i];
        }
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
}

void rpir::led_thread::on_exit()
{
    // Turn all LED off.
    for (int i = 0; i < 8; ++i)
    {
        rp_DpinSetState(static_cast<rp_dpin_t>(i), RP_LOW);
    }
}
