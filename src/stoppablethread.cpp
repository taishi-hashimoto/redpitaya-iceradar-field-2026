#include "stoppablethread.hpp"


rpir::stoppable_thread::stoppable_thread()
    : m_thread()
    , m_running(false)
{

}

rpir::stoppable_thread::~stoppable_thread()
{

}

bool rpir::stoppable_thread::is_running() const
{
    return m_running.load(std::memory_order_acquire);
}

void rpir::stoppable_thread::run()
{
    on_init();
    m_running.store(true, std::memory_order_release);
    while (is_running())
    {
        on_each();
    }
    on_exit();
}

void rpir::stoppable_thread::start()
{
    m_thread = std::thread([this]() { this->run(); });
}

void rpir::stoppable_thread::stop()
{
    m_running.store(false, std::memory_order_release);
}

void rpir::stoppable_thread::join()
{
    m_thread.join();
}

void rpir::stoppable_thread::on_init()
{

}

void rpir::stoppable_thread::on_each()
{
    
}

void rpir::stoppable_thread::on_exit()
{
    
}