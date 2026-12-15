#ifndef RPIR_INIT_HPP
#define RPIR_INIT_HPP

#include "config.hpp"

namespace rpir {

int init(const rpir::config& conf);

/// @brief Get the model name of the Red Pitaya by sending a request to API control thread.
/// @param conf Path to the configuration file.
/// @return Model name if the request is successful, empty string otherwise (possibly due to timeout or connection error).
std::string get_model_name(const rpir::config& conf);

}

#endif
