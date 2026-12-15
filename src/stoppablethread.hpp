#ifndef RPIR_THREAD_HPP
#define RPIR_THREAD_HPP

#include <thread>
#include <atomic>

namespace rpir {

/// @brief Base class of a thread that can be started and stopped.
class stoppable_thread
{
    std::thread m_thread;
    std::atomic<bool> m_running;

public:
    stoppable_thread();

    virtual ~stoppable_thread();

    /// @brief Indicate if the main loop is running.
    bool is_running() const;

    /// @brief Run the main loop.
    virtual void run();

    /// @brief Start the thread.
    virtual void start();

    /// @brief Stop the thread.
    virtual void stop();

    /// @brief Wait the thread to stop and join.
    virtual void join();

protected:

    /// @brief Called before starting the main loop.
    virtual void on_init();

    /// @brief Called for each iteration of the main loop.
    virtual void on_each();

    /// @brief Called after stopping the main loop.
    virtual void on_exit();
};

}


#endif
