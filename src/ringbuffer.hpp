#ifndef RPIR_RINGBUFFER_HPP
#define RPIR_RINGBUFFER_HPP

#include "sharedringbuffer.hpp"

namespace rpir {

class block_header : public ::block_header
{
public:
    int32_t microsec;
    int64_t timestamp;

    /// @brief Store the current timestamp.
    void time()
    {
        auto now = std::chrono::system_clock::now();
        auto us = std::chrono::duration_cast<std::chrono::microseconds>(now.time_since_epoch()).count();
        auto ans = std::div(us, (int64_t)1'000'000);
        timestamp = ans.quot;
        microsec = ans.rem;
    }
};

}

#endif
