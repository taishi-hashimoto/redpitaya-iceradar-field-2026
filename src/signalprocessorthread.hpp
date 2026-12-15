#ifndef RPIR_DSPTHREAD_HPP
#define RPIR_DSPTHREAD_HPP

#include <zmq.hpp>
#include <vector>
#include <iostream>
#include <numeric>
#include <algorithm>
#include "config.hpp"
#include "led.hpp"
#include "ringbuffer.hpp"
#include "stoppablethread.hpp"
#include "gnssthread.hpp"


namespace rpir {

/// @brief Packet structure from the signal processor to file writer.
/// @tparam T Element type.
template<typename T>
class signal_processor_packet
{
public:

    struct header
    {
        uint32_t decimation;
        uint32_t size;
        float base_clock;
        int32_t microsec;
        int64_t timestamp;
        gnss_data gnss;
    };



private:

    header m_head;

public:

    header& head()
    {
        return m_head;
    }

    static size_t get_bytes(size_t size)
    {
        return sizeof(header) + sizeof(T) * size * 2;
    }

    T* data()
    {
        return reinterpret_cast<T*>(&m_head + 1);
    }

    T* data_ch1()
    {
        return data();
    }

    T* data_ch2()
    {
        return data() + head().size;
    }
};


/// @brief Base class of the signal processor.
/// @tparam T Element type.
/// @tparam packet_type Packet sent to the successive computation.
template<typename T, typename packet_type = signal_processor_packet<T> >
class signal_processor_thread : public stoppable_thread
{
protected:

    typedef packet_type packet;
    // typedef shared_ringbuffer<int16_t, rpir::block_header> ringbuffer_type;
    typedef shared_ringbuffer<float, rpir::block_header> ringbuffer_type;
    typedef ringbuffer_type::block_accessor block_accessor;
    typedef stoppable_thread base_class;

    struct message 
    {
        zmq::socket_t& sock;
        zmq::message_t msg;
        packet& raw;

        message(zmq::socket_t& sock, size_t size)
            : sock(sock)
            , msg(packet::get_bytes(size))
            , raw(*reinterpret_cast<packet*>(msg.data()))
        {
            head().size = size;
        }

        /// @brief Header of the packet in this message.
        typename packet::header& head()
        {
            return raw.head();
        }

        void time(int64_t timestamp, int32_t microsec)
        {
            head().microsec = microsec;
            head().timestamp = timestamp;
        }

        void send()
        {
            sock.send(msg, zmq::send_flags::dontwait);
        }

        T* ch1()
        {
            return raw.data_ch1();
        }

        T* ch2()
        {
            return  raw.data_ch2();
        }

    };

    const config& m_conf;
    zmq::context_t m_ctx, m_ctx2;
    zmq::socket_t m_sock, m_sock2;
    led m_led;
    size_t m_nblocks;
    size_t m_blocksize;
    // shared_ringbuffer<int16_t, rpir::block_header> m_ch1, m_ch2;
    ringbuffer_type m_ch1, m_ch2;
    rpir::gnss_thread m_gnss;
    size_t m_decimation;
    float m_base_clock;

public:

    signal_processor_thread(const config& conf)
        : m_conf(conf)
        , m_ctx()
        , m_ctx2()
        , m_sock(m_ctx, zmq::socket_type::pull)
        , m_sock2(m_ctx2, zmq::socket_type::push)
        , m_led(m_conf)
        , m_nblocks(m_conf.nblocks())
        , m_blocksize(m_conf.block_size())
        , m_ch1(m_conf.file_ch1(), m_nblocks, m_blocksize, m_conf.remove_on_exit())
        , m_ch2(m_conf.file_ch2(), m_nblocks, m_blocksize, m_conf.remove_on_exit())
        , m_gnss(conf)
        , m_decimation(m_conf.decimation())
        , m_base_clock(m_conf.base_clock())
    {
        // Rx, from ringbuffer
        m_sock.set(zmq::sockopt::rcvhwm, 2048);
        m_sock.set(zmq::sockopt::linger, 0);
        m_sock.set(zmq::sockopt::rcvtimeo, 10);
        m_sock.connect(m_conf.mq_rb());

        // Tx, to the filewriter
        m_sock2.set(zmq::sockopt::sndhwm, 2048);
        m_sock2.set(zmq::sockopt::immediate, 1);
        m_sock2.set(zmq::sockopt::linger, 0);
        m_sock2.set(zmq::sockopt::sndtimeo, 10);
        m_sock2.bind(m_conf.mq_sp());

        m_conf.show();
        std::cout << "  Size in bytes = " << m_ch1.total_bytes() << std::endl;
        std::cout << "Packet size in bytes = " << packet::get_bytes(m_blocksize) << std::endl;
    }

    virtual void start()
    {
        m_gnss.start();
        base_class::start();
    }

    virtual void stop()
    {
        m_gnss.stop();
        base_class::stop();
    }

    virtual void join()
    {
        m_gnss.join();
        base_class::join();
    }

    virtual void on_init()
    {
        m_led.on(m_conf.led_sp_status());
        m_ch1.invalidate();
        m_ch2.invalidate();

        std::cout << std::endl;
        std::cout << "-- PROCESSING STARTED --" << std::endl;
        std::cout << std::endl;
        std::cout << "Press Ctrl + C to exit." << std::endl;
        std::cout << std::endl;
    }

    virtual void on_each()
    {
        // Receive block index from ringbuffer.
        zmq::message_t recv;
        try {
            if (m_sock.recv(recv, zmq::recv_flags::none))
            {
                auto index = reinterpret_cast<uint32_t*>(recv.data());

                auto blk1 = m_ch1.block(static_cast<size_t>(*index));
                auto blk2 = m_ch2.block(static_cast<size_t>(*index));

                on_new_data(blk1, blk2);

                blk1.head().invalidate();
                blk2.head().invalidate();
            }
        }
        catch (const zmq::error_t& e)
        {
            if (e.num() == EAGAIN)
            {
                return;
            }
            else
            {
                throw;
            }
        }
    }

    /// @brief Prepare message structure for zmq socket.
    /// @param timestamp Timestamp to be set on the message.
    /// @param microsec Microsecond part of the timestamp set on the message.
    /// @return zmq::message_t + signal_processor_packet.
    message prepare_message(int64_t timestamp, int32_t microsec)
    {
        auto msg = message(m_sock2, m_blocksize);
        msg.time(timestamp, microsec);
        msg.head().gnss = m_gnss.get();
        msg.head().decimation = m_decimation;
        msg.head().base_clock = m_base_clock;
        return msg;
    }

    /// @brief Called when new data arrived.
    /// @param ch1 New ringbuffer block for the channel 1.
    /// @param ch2 New ringbuffer block for the channel 2.
    virtual void on_new_data(block_accessor ch1, block_accessor ch2)
    {
        // Once signal processing is done, send message to the successive processor.
        // auto msg = prepare_message(...);
        // // Here, copy data to msg.ch1(), msg.ch2().
        // msg.send();
    }

    virtual void on_exit()
    {
        m_led.off(m_conf.led_sp_status());

        std::cout << std::endl;
        std::cout << "-- PROCESSING STOPPED --" << std::endl;
        std::cout << std::endl;
    }
};

}

#endif
