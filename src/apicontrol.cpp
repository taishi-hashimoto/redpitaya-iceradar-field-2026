#include <zmq.hpp>
#include <signal.h>
#include <iostream>
#include <sstream>
#include "config.hpp"
#include "ledthread.hpp"
#include "rp.h"
#include "rp_hw-profiles.h"


volatile sig_atomic_t sig_int = 0;


void sig_handler(int)
{
    sig_int = 1;
}


int main(int argc, char* argv[])
{
    if (argc != 2)
    {
        std::cerr << "Configuration file is needed." << std::endl;
        return EXIT_FAILURE;
    }

    if (signal(SIGINT, sig_handler) == SIG_ERR) {
        std::cerr << "Error in setting signal handler." << std::endl;
        return EXIT_FAILURE;
    }

    // Load configuration file.
    rpir::config conf(argv[1]);

    // Initialize the API with reset.
    if (rp_Init() != RP_OK)
    {
        std::cerr << "RedPitaya API initialization failed!" << std::endl;
        return EXIT_FAILURE;
    }

    // Read some profiles from the instrument.
    char* model_name;
    rp_HPGetModelName(&model_name);
    const char* version = rp_GetVersion();
    char* mac_address;
    rp_HPGetModelETH_MAC_Address(&mac_address);

    // Start LED manager.
    rpir::led_thread led_thread(conf);
    led_thread.start();

    // Socket for API init/reset control.
    zmq::context_t ctx;
    zmq::socket_t sock(ctx, zmq::socket_type::rep);
    
    sock.bind(conf["apicontrol"]["mq"].as<std::string>());

    // Turn status LED on.
    rp_DpinSetState(
        static_cast<rp_dpin_t>(conf["led"]["apicontrol"]["status"].as<int>()),
        RP_HIGH);

    while (!sig_int)
    {
        zmq::message_t recv;
        if (!sock.recv(recv, zmq::recv_flags::dontwait))
        {
            // Wait for a while.
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
            continue;
        }
        auto cmd = std::string(reinterpret_cast<char*>(recv.data()), recv.size());
        if (cmd == "init")
        {
            if (!rp_IsApiInit())
            {
                std::cerr << "RedPitaya API init failed!" << std::endl;
                return EXIT_FAILURE;
            }
        }
        else if (cmd == "reset")
        {
            if (rp_Reset() != RP_OK)
            {
                std::cerr << "RedPitaya API reset failed!" << std::endl;
                return EXIT_FAILURE;
            }
        }
        else if (cmd == "model")
        {
            std::ostringstream oss;
            oss << model_name;
            auto s = oss.str();
            zmq::message_t rep(s.begin(), s.end());
            sock.send(rep, zmq::send_flags::dontwait);
            continue;
        }
        else
        {
            // Unknown command.
            std::ostringstream oss;
            oss << "Unknown command: " << cmd << std::endl;
            auto s = oss.str();
            zmq::message_t rep(s.begin(), s.end());
            sock.send(rep, zmq::send_flags::dontwait);
            continue;
        }

        // Send some information back to the client.
        std::ostringstream oss;
        oss << "Model = " << model_name << std::endl;
        oss << "Version = " << version << std::endl;
        oss << "MAC Adress = " << mac_address << std::endl;

        auto s = oss.str();
        zmq::message_t msg(s.begin(), s.end());
        sock.send(msg, zmq::send_flags::dontwait);
    }
    
    led_thread.stop();
    led_thread.join();
    
    // Turn status LED off.
    rp_DpinSetState(static_cast<rp_dpin_t>(
        conf["led"]["apicontrol"]["status"].as<int>()),
        RP_LOW);

    // Release the resources.
    rp_Release();

    return EXIT_SUCCESS;
}
