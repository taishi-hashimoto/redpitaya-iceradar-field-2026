#include <sstream>
#include <iostream>
#include "config.hpp"
#include "init.hpp"

const double rpir::config::speed_of_light = 299792458.;

rpir::config::config(const std::string& path)
    : m_path(path)
    , m_conf(YAML::LoadFile(path))
{

}

std::string rpir::config::path() const
{
    return m_path;
}

const YAML::Node rpir::config::operator [](const std::string& key) const
{
    return m_conf[key];
}

size_t rpir::config::nsamples() const
{
    return m_conf["ringbuffer"]["nsamples"].as<size_t>();
}

double rpir::config::range_max() const
{
    auto max_range_max = buffer_length() * speed_of_light / 2;
    auto range_max = fast_time() * speed_of_light / 2;
    if (range_max >= max_range_max)
    {
        std::ostringstream oss;
        oss << "Range max must be smaller than " << max_range_max
            << " m, where " << range_max << " m was requested.";
        throw std::runtime_error(oss.str());
    }
    return range_max;
}

double rpir::config::fast_time() const
{
    return nsamples() / sampling_rate();
}

double rpir::config::base_clock() const
{
    auto model_name = get_model_name(*this);
    if (model_name.empty())
    {
        std::cerr << "Failed to get model name from API control thread. "
                  << "Assuming the base clock is 250 MHz." << std::endl;
    }
    if (model_name.find("125-14") != std::string::npos)
    {
        return 125e6;
    }
    return 250e6;
}

double rpir::config::sampling_rate() const
{
    return base_clock() / decimation();
}

size_t rpir::config::buffer_size() const
{
    return 16 * 1024;  // ADC_BUFFER_SIZE
}

double rpir::config::buffer_length() const
{
    return static_cast<double>(buffer_size()) / sampling_rate();
}

int rpir::config::decimation() const
{
    return m_conf["ringbuffer"]["decimation"].as<int>();
}

double rpir::config::trigger_level() const
{
    return m_conf["ringbuffer"]["trigger"]["level"].as<double>();
}

std::string rpir::config::file_ch1() const
{
    return m_conf["ringbuffer"]["ch1"]["file"].as<std::string>();
}

std::string rpir::config::file_ch2() const
{
    return m_conf["ringbuffer"]["ch2"]["file"].as<std::string>();
}

std::string rpir::config::mq_rb() const
{
    return m_conf["ringbuffer"]["mq"].as<std::string>();
}

bool rpir::config::remove_on_exit() const
{
    return m_conf["ringbuffer"]["remove_on_exit"].as<bool>();
}

size_t rpir::config::nblocks() const
{
    return m_conf["ringbuffer"]["nblocks"].as<size_t>();
}

size_t rpir::config::block_size() const
{
    return nsamples();
}

std::string rpir::config::mq_sp() const
{
    return m_conf["signalprocessor"]["mq"].as<std::string>();
}

size_t rpir::config::nave() const
{
    return m_conf["signalprocessor"]["nave"].as<size_t>();
}

std::string rpir::config::mq_led() const
{
    return m_conf["led"]["mq"].as<std::string>();
}

int8_t rpir::config::led_gnss_status() const
{
    return m_conf["led"]["gnss"]["status"].as<int8_t>();
}

int8_t rpir::config::led_gnss_error() const
{
    return m_conf["led"]["gnss"]["error"].as<int8_t>();
}

int8_t rpir::config::led_rb_status() const
{
    return m_conf["led"]["ringbuffer"]["status"].as<int8_t>();
}

int8_t rpir::config::led_rb_error() const
{
    return m_conf["led"]["ringbuffer"]["error"].as<int8_t>();
}

int8_t rpir::config::led_sp_status() const
{
    return m_conf["led"]["signalprocessor"]["status"].as<int8_t>();
}

int8_t rpir::config::led_sp_error() const
{
    return m_conf["led"]["signalprocessor"]["error"].as<int8_t>();
}

std::string rpir::config::mq_gnss() const
{
    return m_conf["gnss"]["mq"].as<std::string>();
}

void rpir::config::show() const
{
    std::cout << "path = \"" << path() << "\"" << std::endl;
    std::cout << "ringbuffer.mq = " << mq_rb() << std::endl;
    std::cout << "max. range = " << range_max() << " m" << std::endl;
    std::cout << "fast time = " << fast_time()*1e6 << " us" << std::endl;
    std::cout << "Decimation = " << decimation() << std::endl;
    std::cout << "Samling rate = " << sampling_rate()/1e6 << " MHz" << std::endl;
    std::cout << "Samling interval = " << 1/sampling_rate()*1e6 << " us" << std::endl;
    std::cout << "Buffer size = " << buffer_size()  << std::endl;
    std::cout << "Buffer length = " << buffer_length() * 1e6 << " us" << std::endl;
    std::cout << "Ringbuffer files:" << std::endl;
    std::cout << "  ch1 = /dev/shm/" << file_ch1() << std::endl;
    std::cout << "  ch2 = /dev/shm/" << file_ch2() << std::endl;
    std::cout << "  Remove on exit = " << (remove_on_exit() ? "yes" : "no") << std::endl;
    std::cout << "  No. blocks = " << nblocks() << std::endl;
    std::cout << "  Block size = " << block_size() << std::endl;
}
