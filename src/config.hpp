#ifndef RPIR_CONFIG_HPP
#define RPIR_CONFIG_HPP

#include <string>
#include <yaml-cpp/yaml.h>

namespace rpir {

/// @brief Configuration file parser for redpitaya-ringbuffer.
class config
{
    std::string m_path;
    YAML::Node m_conf;

    static const double speed_of_light;

public:

    config(const std::string& path);

    std::string path() const;

    const YAML::Node operator [](const std::string& key) const;

    // ############# Radar settings ##############

    /// @brief Maximum range in m.
    double range_max() const;

    /// @brief Fast time for a single range profile.
    double fast_time() const;

    // ############# Sampler settings ##############

    double base_clock() const;

    /// @brief Sampling rate.
    /// @note Should be checked by the communication with RedPitaya.
    double sampling_rate() const;

    /// @brief Size of the ADC buffer.
    /// @note Should be checked by the communication with RedPitaya.
    size_t buffer_size() const;

    double buffer_length() const;

    /// @brief Decimation factor for the sampler.
    int decimation() const;

    /// @brief The number of samples in a single range profile.
    /// @note This is same as block_size below.
    size_t nsamples() const;

    /// @brief Trigger level for the sampler.
    double trigger_level() const;

    // ############# Ringbuffer settings ##############

    /// @brief Ringbuffer file for the channel 1 on the shared memory.
    std::string file_ch1() const;
    /// @brief Ringbuffer file for the channel 2 on the shared memory.

    std::string file_ch2() const;

    /// @brief ZeroMQ connection name from ringbuffer to signalprocessor.
    std::string mq_rb() const;

    /// @brief Indicate if ringbuffer files will be removed on exit.
    bool remove_on_exit() const;

    /// @brief The number of blocks in the ringbuffer.
    size_t nblocks() const;

    /// @brief The size of each block in the ringbuffer.
    /// @note This is same as nsamples above.
    size_t block_size() const;

    // ############# Signalprocessor settings ##############

    /// @brief ZeroMQ connection name from signalprocessor to successive computation.
    std::string mq_sp() const;

    /// @brief The number of averaging for the range profile.
    size_t nave() const;

    // ############# LED settings ################

    /// @brief ZeroMQ connection name for LED driver to accept the request.
    std::string mq_led() const;

    int8_t led_gnss_status() const;
    int8_t led_gnss_error() const;
    int8_t led_rb_status() const;
    int8_t led_rb_error() const;
    int8_t led_sp_status() const;
    int8_t led_sp_error() const;

    // ############# GNSS settings ###############

    /// @brief ZeroMQ connection name for GNSS data.
    std::string mq_gnss() const;

    // ############# Misc ###############

    void show() const;

};  // class Config

}  // namespace rpir

#endif