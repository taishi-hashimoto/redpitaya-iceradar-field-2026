#include <string>
#include <iostream>
#include <vector>
#include <complex>
#include <fstream>
#include <filesystem>
#include "rp.h"
#include "rp_hw-profiles.h"
#include "config.hpp"


int main(int argc, char* argv[])
{
    if (argc != 2)
    {
        std::cerr << "Configuration file is needed." << std::endl;
        return EXIT_FAILURE;
    }

    auto conf = rpir::config(argv[1]);

    // rpir::signal_processor_thread<double> sp_thread(conf);

    // Rx settings.
    char* model_name;
    rp_HPGetModelName(&model_name);
    std::cout << "Model name = " << model_name << std::endl;

    auto decimation = static_cast<rp_acq_decimation_t>(conf.decimation());

    if (rp_InitReset(false) != RP_OK)
    {
        std::cerr << "Failed to initialize Red Pitaya." << std::endl;
        return EXIT_FAILURE;
    }

    rp_AcqReset();

    rp_AcqSetDecimation(decimation);
    std::cout << "Decimation (config) = " << decimation << std::endl;

    rp_acq_decimation_t decimation_read;
    rp_AcqGetDecimation(&decimation_read);
    std::cout << "Decimation (write -> read) = " << decimation_read << std::endl;

    float sampling_rate;
    rp_AcqGetSamplingRateHz(&sampling_rate);
    std::cout << "Sampling rate = " << sampling_rate << " Hz" << std::endl;

    // Release the resources.
    rp_Release();

    return EXIT_SUCCESS;
}