#include <signal.h>
#include <zmq.hpp>
#include <iostream>
#include <thread>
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

    // Initialize the API.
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

    // Read some profiles from the instrument.

    const char* version = rp_GetVersion();
    char* mac_address;
    rp_HPGetModelETH_MAC_Address(&mac_address);

    std::cout << "Model = " << model_name << std::endl;
    std::cout << "Version = " << version << std::endl;
    std::cout << "MAC Adress = " << mac_address << std::endl;

    // Reset acq.
    rp_AcqReset();

    // Set decimation from the configuration.
    rp_AcqSetDecimation(decimation);

    // Initialize ringbuffers.
    shared_ringbuffer<float, rpir::block_header> ch1(file_ch1, nblocks, block_size, remove_on_exit);
    shared_ringbuffer<float, rpir::block_header> ch2(file_ch2, nblocks, block_size, remove_on_exit);
    
    // Clear the ring buffer to remove the previous data.
    ch1.clear();
    ch2.clear();

    // Show configuration.
    std::cout << std::endl;
    std::cout << "-- CONFIGURATION LOADED --" << std::endl;
    std::cout << std::endl;
    conf.show();
    std::cout << "  Size in bytes = " << ch1.total_bytes() << std::endl;

    // Triggering setting.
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

    // Indicator LED on.
    // rp_DpinSetState(led_status, RP_HIGH);
    led.on(led_status);

    std::cout << std::endl;
    std::cout << "-- SAMPLING STARTED --" << std::endl;
    std::cout << std::endl;
    std::cout << "Press Ctrl + C to exit." << std::endl;
    std::cout << std::endl;

    // Main loop
    while (!sig_int)
    {
        // Start the sampling.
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

        // Wait for trigger.
        rp_AcqSetTriggerSrc(trig_src);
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
        if ((ret = rp_AcqGetDataV(RP_CH_1, pos0, &size1, buf1.begin())) != RP_OK)
        {
            std::cerr << "Error occurred in acquireing ch1: " << ret << std::endl;
            break;
        }
        buf1.written(size1);
        // Copy data from channel 2.
        size2 = size;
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

    // Release the resources.
    rp_Release();

    std::cout << std::endl;
    std::cout << "-- API RELEASED --" << std::endl;
    std::cout << std::endl;

    return EXIT_SUCCESS;
}
