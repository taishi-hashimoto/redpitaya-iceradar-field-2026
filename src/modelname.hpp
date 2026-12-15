#ifndef RPIR_MODELNAME_HPP
#define RPIR_MODELNAME_HPP

#include "config.hpp"

namespace rpir {

/// @brief Get the model name of the Red Pitaya by sending a request to API control thread.
/// @param conf Path to the configuration file.
/// @return Model name if the request is successful, empty string otherwise (possibly due to timeout or connection error).
std::string get_model_name(const rpir::config& conf);

}

#endif
