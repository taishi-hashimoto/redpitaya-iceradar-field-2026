#include <string>
#include <iostream>
#include <vector>
#include <complex>
#include <fstream>
#include <filesystem>
#include "config.hpp"
// #include "signalprocessorthread.hpp"


int main(int argc, char* argv[])
{
    if (argc != 2)
    {
        std::cerr << "Configuration file is needed." << std::endl;
        return EXIT_FAILURE;
    }

    auto conf = rpir::config(argv[1]);

    // rpir::signal_processor_thread<double> sp_thread(conf);

    

    // Tx settings.
    auto ncodes = conf["waveform"]["code"]["symbols"].size();
    std::cout << "ncodes = " << ncodes << std::endl;
    auto path_waveform = conf["waveform"]["path"]["pulse"].as<std::string>();
    std::cout << path_waveform << std::endl;
}