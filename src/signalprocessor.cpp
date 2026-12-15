#include <signal.h>
#include <yaml-cpp/yaml.h>
#include <zmq.hpp>
#include <iostream>
#include <thread>
#include <vector>
#include <algorithm>
#include <numeric>
#include "signalprocessorthread.hpp"


volatile sig_atomic_t sig_int = 0;
volatile sig_atomic_t sig_usr = 0;

void sigint_handler(int)
{
    sig_int = 1;
}

void sigusr_handler(int)
{
    sig_usr = 1;
}


class signalprosessor : public rpir::signal_processor_thread<double>
{
    size_t m_nave;
    std::vector<double> m_ch1ave, m_ch2ave;
    std::vector<int32_t> m_microsec;
    std::vector<int64_t> m_timestamp;
    size_t m_counter;

public:

    signalprosessor(const rpir::config& conf)
        : signal_processor_thread(conf)
        , m_nave(m_conf.nave())
        , m_ch1ave(m_blocksize)
        , m_ch2ave(m_blocksize)
        , m_microsec()
        , m_timestamp()
        , m_counter()
    {
        std::cout << "No. averages = " << m_nave << std::endl;
    }

    virtual void on_new_data(block_accessor ch1, block_accessor ch2)
    {
        // Read timestamp.
        m_microsec.push_back(ch1.head().microsec);
        m_timestamp.push_back(ch1.head().timestamp);
        // Read data and add to buffer.
        std::transform(m_ch1ave.begin(), m_ch1ave.end(), ch1.cbegin(), m_ch1ave.begin(), std::plus<>());
        std::transform(m_ch2ave.begin(), m_ch2ave.end(), ch2.cbegin(), m_ch2ave.begin(), std::plus<>());
        ++m_counter;
        if (m_counter == m_nave)
        {
            // Initialize the message packet.
            auto msg = prepare_message(m_timestamp.front(), m_microsec.front());

            // Pack averaged data into msg.
            std::transform(m_ch1ave.begin(), m_ch1ave.end(), msg.ch1(), [this](double x) { return x / m_nave; });
            std::transform(m_ch2ave.begin(), m_ch2ave.end(), msg.ch2(), [this](double x) { return x / m_nave; });

            // Send the message.
            msg.send();

            // Reset the buffer.
            std::fill(m_ch1ave.begin(), m_ch1ave.end(), 0.);
            std::fill(m_ch2ave.begin(), m_ch2ave.end(), 0.);

            // Do some checks about timestamp.
            if (sig_usr) {
                std::vector<double> t(m_timestamp.size());
                std::transform(m_timestamp.begin(), m_timestamp.end(), m_microsec.begin(), t.begin(), [](int64_t s, int32_t us) { return static_cast<double>(s) + us*1e-6; });
                std::vector<double> dt(t.size());
                std::adjacent_difference(t.begin(), t.end(), dt.begin());
                dt[0] = 0.;  // First is not needed.
                double sum = std::accumulate(dt.begin(), dt.end(), 0.);
                double mean = sum / (dt.size() - 1);
                double sqsum = std::inner_product(dt.begin(), dt.end(), dt.begin(), 0.);
                double stdev = std::sqrt(sqsum / (dt.size() - 1) - mean * mean);
                double minimum = *std::min_element(dt.begin() + 1, dt.end());
                double maximum = *std::max_element(dt.begin() + 1, dt.end());
                auto fix = msg.head().gnss.fix;
                std::cout << (fix == 1 ? "*" : fix == 2 ? "@" : " ");  // GNSS stat
                std::cout << "min = " << minimum*1e6 << " us, max = " << maximum*1e6 << " us, mean = " << mean*1e6 << " us, stdev = " << stdev*1e6 << " us" << std::endl;
                sig_usr = 0;
            }
            m_counter = 0;
            m_microsec.clear();
            m_timestamp.clear();
        }
    }
};


int main(int argc, char* argv[])
{
    if (argc != 2)
    {
        std::cerr << "Configuration file is needed." << std::endl;
        return EXIT_FAILURE;
    }
    if (signal(SIGINT, sigint_handler) == SIG_ERR) {
        std::cerr << "Error in setting signal handler." << std::endl;
        return EXIT_FAILURE;
    }
    if (signal(SIGUSR1, sigusr_handler) == SIG_ERR) {
        std::cerr << "Error in setting signal handler." << std::endl;
        return EXIT_FAILURE;
    }

    // Load configuration file.
    rpir::config conf(argv[1]);

    // Start the signal processor thread.
    signalprosessor sp_thread(conf);
    sp_thread.start();

    // Start the main loop.
    while (!sig_int)
    {
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }

    // Wait the signal processor thread to exit.
    sp_thread.stop();
    sp_thread.join();

    return EXIT_SUCCESS;
}
