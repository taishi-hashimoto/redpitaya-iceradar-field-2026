#include <iostream>
#include <vector>
#include <numeric>
#include <algorithm>
#include <cmath>
#include <random>
#include <thread>
#include <zmq.hpp>
#include "sharedringbuffer.hpp"


class custom_header : public block_header
{
public:
    int32_t microsec;
    int64_t timestamp;

    void time()
    {
        auto now = std::chrono::system_clock::now();
        auto us = std::chrono::duration_cast<std::chrono::microseconds>(now.time_since_epoch()).count();
        auto ans = std::div(us, 1'000'000LL);
        timestamp = ans.quot;
        microsec = ans.rem;
        std::cout << timestamp << std::endl;
        std::cout << microsec << std::endl;
    }
};

const size_t s = sizeof(custom_header);

int main() {
    std::random_device seed_gen;
    std::mt19937 engine(seed_gen());
    std::normal_distribution<> dist(0, 1.0);

    zmq::context_t m_ctx;
    zmq::socket_t m_sock(m_ctx, zmq::socket_type::pub);
    // Socket for messages.
    m_sock.connect("tcp://127.0.0.1:5184");
    std::this_thread::sleep_for(std::chrono::milliseconds(10));

    shared_ring_buffer<float, custom_header> rb("/test", 10, 10);
    rb.clear();

    std::cout << rb.block_count() << std::endl;
    std::cout << rb.block_size() << std::endl;
    std::cout << rb.block_bytes() << std::endl;

    std::vector<double> buf(rb.block_size());
    
    std::cout << "--" << std::endl;

    std::vector<float> v(10);

    while (true)
    {
        // data.
        std::for_each(v.begin(), v.end(), [&dist, &engine](float& x) { x = dist(engine);});
        std::this_thread::sleep_for(std::chrono::seconds(1));
        auto& block = rb.current_block();
        auto index = block.index();
        auto& head = block.head();
        head.time();
        block.lock();
        block.set_flag(0);
        block.set_flag(5);
        block.set_flag(4);
        for (int i = 0; i < 8; ++i)
        {

        }
        std::copy_n(v.begin(), 5, block.begin());
        block.written(5);
        std::copy_n(v.begin() + 5, 5, block.begin());
        block.written(5);
        block.finalize();
        m_sock.send(zmq::buffer(&index, sizeof(index)), zmq::send_flags::dontwait);
        // std::cin.get();
    }

    return 0;
}
