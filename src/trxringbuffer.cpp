#include <signal.h>
#include <zmq.hpp>
#include <iostream>
#include <vector>
#include <thread>
#include <complex>
#include <fstream>
#include <filesystem>
#include "ringbuffer.hpp"
#include "config.hpp"
#include "led.hpp"
#include "init.hpp"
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

    char* model_name;
    rp_HPGetModelName(&model_name);
    bool is_125_14 = (std::string(model_name).find("125-14") != std::string::npos);
    
    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````
    //                            Tx configuration.
    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````

    auto ncodes = conf["waveform"]["code"]["symbols"].size();
    auto path_waveform_trigger = conf["waveform"]["path"]["trigger"].as<std::string>();
    auto path_waveform_pulse = conf["waveform"]["path"]["pulse"].as<std::string>();
    auto file_size = std::filesystem::file_size(path_waveform_trigger);
    auto nbytes = file_size / ncodes;
    auto nsamples = nbytes / sizeof(float);
    auto tx_sampling_rate = conf["waveform"]["sampling_rate"].as<float>();
    auto duration = nsamples / tx_sampling_rate;
    // NOTE: Waveform frequency is always based on ADS_BUFFER_SIZE, not the
    //       actual waveform length. 
    auto tx_frequency = tx_sampling_rate / ADC_BUFFER_SIZE;
    auto tx_amp_trigger = conf["waveform"]["amplitude"]["trigger"].as<float>();
    auto tx_amp_pulse = conf["waveform"]["amplitude"]["pulse"].as<float>();

    // Show configuration.
    std::cout << std::endl;
    std::cout << "-- Tx CONFIGURATION LOADED --" << std::endl;
    std::cout << std::endl;

    std::cout << "ncodes = " << ncodes << std::endl;
    std::cout << "file size = " << file_size << std::endl;
    std::cout << "nsamples = " << nsamples << std::endl;
    std::cout << "duration = " << duration << std::endl;
    std::cout << "tx_frequency = " << tx_frequency << std::endl;
    std::cout << "amplitude (trigger, pulse) = " << tx_amp_trigger
        << ", " << tx_amp_pulse << std::endl;

    // Load waveforms.
    std::vector<std::vector<float> > trigger(ncodes);
    for (auto& each : trigger) {
        each.resize(nsamples);
    }
    std::vector<std::vector<float> > waveform(ncodes);
    for (auto& each : waveform) {
        each.resize(nsamples);
    }
    std::ifstream ifs1(path_waveform_trigger, std::ios::binary | std::ios::in);
    for (size_t ic = 0; ic < ncodes; ++ic) {
        ifs1.read(reinterpret_cast<char*>(trigger[ic].data()), nbytes);
    }
    std::ifstream ifs2(path_waveform_pulse, std::ios::binary | std::ios::in);
    for (size_t ic = 0; ic < ncodes; ++ic) {
        ifs2.read(reinterpret_cast<char*>(waveform[ic].data()), nbytes);
    }

    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````
    //                            Rx configuration.
    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````

    auto nblocks = conf.nblocks();
    auto file_ch1 = conf.file_ch1();
    auto file_ch2 = conf.file_ch2();
    auto remove_on_exit = conf.remove_on_exit();

    // Duration to get a single range profile in second.
    auto fast_time = conf.fast_time();
    auto sampling_rate = conf.sampling_rate();
    if (is_125_14)
    {
        sampling_rate = 125e6;  // TODO: fix this hardcoding...
    }
    auto block_size = static_cast<size_t>(std::ceil(fast_time * sampling_rate));
    if (block_size > ADC_BUFFER_SIZE)
    {
        std::cerr << "Buffer too large" << std::endl;
        return EXIT_FAILURE;
    }

    auto decimation = static_cast<rp_acq_decimation_t>(conf.decimation());
    auto trigger_level = conf.trigger_level();

    auto led_status = static_cast<rp_dpin_t>(conf.led_rb_status());
    auto led_error = static_cast<rp_dpin_t>(conf.led_rb_error());

    // Prepare message queue.
    zmq::context_t ctx;
    zmq::socket_t sock(ctx, zmq::socket_type::push);
    sock.set(zmq::sockopt::sndhwm, 2048);
    sock.set(zmq::sockopt::immediate, 1);
    sock.set(zmq::sockopt::linger, 0);
    sock.bind(conf.mq_rb());

    // Initialize ringbuffers.
    // shared_ringbuffer<int16_t, rpir::block_header> ch1(file_ch1, nblocks, block_size, remove_on_exit);
    // shared_ringbuffer<int16_t, rpir::block_header> ch2(file_ch2, nblocks, block_size, remove_on_exit);
    shared_ringbuffer<float, rpir::block_header> ch1(file_ch1, nblocks, block_size, remove_on_exit);
    shared_ringbuffer<float, rpir::block_header> ch2(file_ch2, nblocks, block_size, remove_on_exit);

    // Clear the ring buffer to remove the previous data.
    ch1.clear();
    ch2.clear();

    // Show configuration.
    std::cout << std::endl;
    std::cout << "-- Rx CONFIGURATION LOADED --" << std::endl;
    std::cout << std::endl;
    conf.show();
    std::cout << "  Size in bytes = " << ch1.total_bytes() << std::endl;

    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````
    //                          API initialization.
    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````

    // Initialize the API.
    // if (rp_Init() != RP_OK)
    if (rpir::init(conf) != RP_OK)
    {
        std::cerr << "RedPitaya API initialization failed!" << std::endl;
        return EXIT_FAILURE;
    }

    std::cout << std::endl;
    std::cout << "-- API INITIALIZED --" << std::endl;
    std::cout << std::endl;
    
    // Start LED manager.
    // rpir::led_thread led_thread(conf);
    // led_thread.start();
    rpir::led led(conf);

    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````
    //                           Rx initialization.
    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````

    // Reset acq.
    rp_AcqReset();

    // Set decimation from the configuration.
    rp_AcqSetDecimation(decimation);

    // Rx triggering setting.
    rp_AcqSetArmKeep(false);

    rp_acq_trig_src_t trig_src = RP_TRIG_SRC_EXT_PE;
    if (is_125_14)
    {
        trig_src = RP_TRIG_SRC_CHA_PE;
        rp_AcqSetTriggerLevel(RP_T_CH_1, trigger_level);
    }
    else
    {
        trig_src = RP_TRIG_SRC_EXT_PE;
        rp_SetExternalTriggerLevel(trigger_level);
    }
    rp_AcqSetTriggerDelay(ADC_BUFFER_SIZE/2 - 1);  // -1 for trigger position.

    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````
    //                            Tx initialization.
    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````

    rp_GenReset();
    rp_GenOutEnableSync(true);

    // Ch. 1: Trigger signal.
    rp_GenWaveform(RP_CH_1, RP_WAVEFORM_ARBITRARY);
    rp_GenWaveform(RP_CH_2, RP_WAVEFORM_ARBITRARY);

    // TODO: trigger should be a single array.
    if (rp_GenArbWaveform(RP_CH_1, trigger[0].data(), trigger[0].size()) != RP_OK)
    {
        throw std::runtime_error("Failed to generate waveform.");
    }

    rp_GenFreq(RP_CH_1, tx_frequency);
    rp_GenFreq(RP_CH_2, tx_frequency);

    rp_GenAmp(RP_CH_1, tx_amp_trigger);
    rp_GenAmp(RP_CH_2, tx_amp_pulse);

    // Set both channel to have a single shot on trigger.
    rp_GenMode(RP_CH_1, RP_GEN_MODE_BURST);
    rp_GenBurstCount(RP_CH_1, 1);
    rp_GenBurstRepetitions(RP_CH_1, 0);
    rp_GenBurstLastValue(RP_CH_1, 0.);

    rp_GenMode(RP_CH_2, RP_GEN_MODE_BURST);
    rp_GenBurstCount(RP_CH_2, 1);
    rp_GenBurstRepetitions(RP_CH_2, 0);
    rp_GenBurstLastValue(RP_CH_2, 0.);

    rp_GenOutEnable(RP_CH_1);
    rp_GenOutEnable(RP_CH_2);

    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````
    //                               Main loop.
    // ________________________________________________________________________
    // ````````````````````````````````````````````````````````````````````````

    std::cout << std::endl;
    std::cout << "-- SAMPLING STARTED --" << std::endl;
    std::cout << std::endl;
    std::cout << "Press Ctrl + C to exit." << std::endl;
    std::cout << std::endl;

    // Indicator LED on.
    // rp_DpinSetState(led_status, RP_HIGH);
    led.on(led_status);

    // Main loop
    size_t icode = 0;
    while (!sig_int)
    {
        // Start sampling.
        rp_AcqStart();

        // Get the current buffer.
        auto& buf1 = ch1.current_block();
        auto& buf2 = ch2.current_block();
        auto& h1 = buf1.head();
        auto& h2 = buf2.head();
        uint32_t index = static_cast<uint32_t>(buf1.index());
        
        // Lock the buffer.
        try
        {
            buf1.lock();
            buf2.lock();
        }
        catch (const lock_state_error& e)
        {
            // Could not lock the buffer, possibly writing too fast.
            // Indicate error by LED and wait for signalprocessor.
            // rp_DpinSetState(led_error, RP_HIGH);
            led.on(led_error);
            std::this_thread::sleep_for(std::chrono::milliseconds(250));
            // rp_DpinSetState(led_error, RP_LOW);
            led.off(led_error);
            std::this_thread::sleep_for(std::chrono::milliseconds(250));
            // Stop DAQ.
            rp_AcqStop();
            continue;
        }

        // Set Rx trigger.
        rp_AcqSetTriggerSrc(trig_src);

        // ____________________________________________________________________
        // ````````````````````````````````````````````````````````````````````
        //                           Tx pulse code.
        // ____________________________________________________________________
        // ````````````````````````````````````````````````````````````````````
        
        // Set Tx waveform.
        if (rp_GenArbWaveform(RP_CH_2, waveform[icode].data(), waveform[icode].size()) != RP_OK)
        {
            throw std::runtime_error("Failed to generate waveform.");
        }
        icode += 1;
        icode %= ncodes;

        // Start Tx pulsing.
        rp_GenSynchronise();

        // Wait for Rx trigger.
        while (!sig_int)
        {
            rp_acq_trig_state_t state = RP_TRIG_STATE_WAITING;
            rp_AcqGetTriggerState(&state);
            if (state == RP_TRIG_STATE_TRIGGERED)
            {
                break;
            }
        }

        // Record the time at trigger.
        h1.time();
        // Copy time to buf2.
        h2.timestamp = h1.timestamp;
        h2.microsec = h1.microsec;

        // Wait buffer to be filled.
        while (!sig_int)
        {
            bool state = false;
            rp_AcqGetBufferFillState(&state);
            if (state)
            {
                break;
            }
        }

        uint32_t pos0, size, size1, size2;
        // Get write pointer at trigger.
        rp_AcqGetWritePointerAtTrig(&pos0);

        int ret;
        // Size to be copied.
        size = buf1.remaining();
        // Copy data from channel 1.
        size1 = size;
        // if ((ret = rp_AcqGetDataRaw(RP_CH_1, pos0, &size1, buf1.begin())) != RP_OK)
        if ((ret = rp_AcqGetDataV(RP_CH_1, pos0, &size1, buf1.begin())) != RP_OK)
        {
            std::cerr << "Error occurred in acquireing ch1: " << ret << std::endl;
            break;
        }
        buf1.written(size1);
        // Copy data from channel 2.
        size2 = size;
        // if ((ret = rp_AcqGetDataRaw(RP_CH_2, pos0, &size2, buf2.begin())) != RP_OK)
        if ((ret = rp_AcqGetDataV(RP_CH_2, pos0, &size2, buf2.begin())) != RP_OK)
        {
            std::cerr << "Error occurred in acquireing ch2: " << ret << std::endl;
            break;
        }
        buf2.written(size2);

        // Finalize the buffer and prepare for the next measurement.
        buf1.finalize();
        buf2.finalize();

        // Notify the signalprocessor with the current index. 
        sock.send(zmq::buffer(&index, sizeof(index)), zmq::send_flags::none);
    }

    std::cout << std::endl;
    std::cout << "-- SAMPLING STOPPED --" << std::endl;
    std::cout << std::endl;

    // Wait led manager to exit.
    // All indicator LED will be off.
    // led_thread.stop();
    // led_thread.join();
    led.off(led_status);
    led.off(led_error);
    
    rp_GenOutDisable(RP_CH_1);
    rp_GenOutDisable(RP_CH_2);

    // Release the resources.
    rp_Release();

    std::cout << std::endl;
    std::cout << "-- API RELEASED --" << std::endl;
    std::cout << std::endl;

    return EXIT_SUCCESS;
}
