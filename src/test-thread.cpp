#include <signal.h>
#include <iostream>
#include <chrono>
#include "stoppablethread.hpp"


volatile sig_atomic_t sig_int = 0;


void sig_handler(int)
{
    sig_int = 1;
}

class test_thread : public rpir::stoppable_thread
{
    virtual void on_init()
    {
        std::cout << "on_init" << std::endl;
    }

    virtual void on_each()
    {
        std::cout << "on_each" << std::endl;
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }

    virtual void on_exit()
    {
        std::cout << "on_exit" << std::endl;
    }
};

int main()
{
    if (signal(SIGINT, sig_handler) == SIG_ERR) {
        std::cerr << "Error in setting signal handler." << std::endl;
        return EXIT_FAILURE;
    }

    test_thread thr;
    thr.start();
    while (!sig_int)
    {
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }
    std::cout << "stopping" << std::endl;
    thr.stop();
    thr.join();
    return 0;
}