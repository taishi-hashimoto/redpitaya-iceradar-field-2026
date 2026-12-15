#include <zmq.hpp>
#include <iostream>
#include <thread>
#include <chrono>
#include "gnssthread.hpp"
#include "config.hpp"



int main(int argc, char* argv[])
{
    if (argc != 2)
    {
        std::cerr << "Configuration file is needed." << std::endl;
        return EXIT_FAILURE;
    }

    auto conf = rpir::config(argv[1]);
    rpir::gnss_thread gnss(conf);
    gnss.start();

    while (true)
    {
        auto data = gnss.get();
        std::cout << data.lat << ", " << data.lon << std::endl;
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }
}
