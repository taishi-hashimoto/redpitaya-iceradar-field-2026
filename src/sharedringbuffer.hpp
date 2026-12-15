#ifndef SHAREDRINGBUFFER_HPP
#define SHAREDRINGBUFFER_HPP

#include <sys/types.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <unistd.h>
#include <string>
#include <cstring>


struct lock_state_error : public std::runtime_error
{
    lock_state_error(const std::string& msg)
        : runtime_error(msg)
    { }
};


struct block_header
{
    /// @brief IO state. 0: Uninitialized, 1: lock, 2: written, 3: read
    int8_t state;

    /// @brief User-defined flag field.
    int8_t flag;

    /// @brief Actual size used in the array.
    int16_t size;

    void lock()
    {
        if (state == 1 || state == 2)
        {
            throw lock_state_error("Writing too fast");
        }
        state = 1;
    }

    void finalize()
    {
        state = 2;
    }

    void invalidate()
    {
        state = 3;
    }

    /// @brief Set or unset a bit in the flag field
    /// @param bit Bit position 0 - 7.
    /// @param on True sets the flag, false unsets it.
    void set_flag(size_t bit, bool on = true)
    {
        int8_t mask = (0x1 << bit);
        int8_t value = on ? 0xff : 0;
        flag = (flag & ~mask) | (value & mask);
    }

    int get_flag(size_t bit) const
    {
        int8_t mask = (0x1 << bit);
        return flag & mask;
    }
};

template<typename T, typename H = block_header>
class shared_ringbuffer
{
    typedef shared_ringbuffer self_t;
    typedef H each_header;
    typedef T value_type;

    class each_block
    {
        each_header m_head;

    public:

        each_header& head()
        {
            return m_head;
        }

        const each_header& head() const
        {
            return m_head;
        }

        T* data()
        {
            return reinterpret_cast<T*>(&m_head + 1);
        }

        const T* data() const
        {
            return reinterpret_cast<const T*>(&m_head + 1);
        }

        T& operator [](size_t index)
        {
            return data()[index];
        }

        const T& operator [](size_t index) const
        {
            return data()[index];
        }
    };

public:

    class block_accessor
    {
        self_t* m_parent;
        size_t m_index;

    public:

        block_accessor(self_t* parent, size_t index)
            : m_parent(parent)
            , m_index(index)
        { }

        size_t index() const
        {
            return m_index;
        }

        void index(size_t value)
        {
            m_index = value;
        }

        each_block& get()
        {
            return m_parent->operator [](m_index);
        }

        const each_block& get() const
        {
            return m_parent->operator [](m_index);
        }

        each_header& head()
        {
            return get().head();
        }

        const each_header& head() const
        {
            return get().head();
        }

        void set_flag(size_t bit, bool on = true)
        {
            head().set_flag(bit, on);
        }

        void flag(size_t bit)
        {
            head().get_flag(bit);
        }

        /// @brief The head of the write pointer.
        /// @return data() + head().size
        T* begin()
        {
            return get().data() + written();
        }

        /// @brief The tail of the write pointer.
        /// @return data() + block_size()
        T* end()
        {
            return get().data() + m_parent->block_size();
        }

        /// @brief The head of the read pointer.
        const T* cbegin() const
        {
            return get().data();
        }

        /// @brief The tail of the read pointer.
        const T* cend() const
        {
            return cbegin() + written();
        }

        /// @brief The head of the read pointer.
        const T* begin() const
        {
            return cbegin();
        }

        /// @brief The tail of the read pointer.
        const T* end() const
        {
            return cend();
        }

        /// @brief Current written size for writing.
        size_t written() const
        {
            return head().size;
        }

        /// @brief Each block size for reading.
        size_t size() const
        {
            return m_parent->block_size();
        }

        /// @brief Return true if this block is fully written.
        bool is_full() const
        {
            return written() == size();
        }

        /// @brief Return the number of writable data.
        size_t remaining() const
        {
            return size() - written();
        }

        /// @brief Moves the write pointer position.
        /// @param size Size of written data.
        void written(size_t size)
        {
            head().size += size;
        }

        /// @brief Lock the current block and reset the header. 
        void lock()
        {
            auto& head = get().head();
            head.lock();
            head.flag = 0;
            head.size = 0;
        }

        /// @brief Finish writing the current block and go to the next block.
        void finalize()
        {
            get().head().finalize();
            // Go to the next block.
            m_index += 1;
            m_index %= m_parent->block_count();
        }
    };

private:

    std::string m_path;
    size_t m_blocksize;
    size_t m_blockcount;
    void* m_addr;
    block_accessor m_current;  // Current block.
    bool m_remove_on_exit;

public:

    /// @brief Initialize a ringbuffer on shared memory.
    shared_ringbuffer(
        const std::string& path,
        size_t block_count,
        size_t block_size,
        bool remove_on_exit = true
    )
        : m_path(path)
        , m_blocksize(block_size)
        , m_blockcount(block_count)
        , m_addr()
        , m_current(this, 0)
        , m_remove_on_exit(remove_on_exit)
    {
        // Create a shared memory.
        int fd = -1;
        if ((fd = shm_open(m_path.c_str(), O_RDWR | O_CREAT, 0644)) == -1)
        {
            std::cout << "Failed to create a shared memory " << m_path << ": " << strerror(errno) << std::endl;
            std::abort();
        }
        // Resize shared memory.
        size_t size = total_bytes();
        if (ftruncate(fd, size) == -1)
        {
            std::cout << "Failed to resize shared memory file: " << m_path << " to " << size  << ": " << strerror(errno) << std::endl;
            std::abort();
        }
        // Open it with mmap.
        if ((m_addr = mmap(NULL, size, PROT_WRITE | PROT_READ, MAP_SHARED, fd, 0)) == MAP_FAILED)
        {
            std::cout << "Failed to map shared memory: " << m_path << std::endl;
            std::abort();
        }
        // Close file descripter as ot is not needed anymore.
        if (close(fd) == -1)
        {
            std::cout << "Failed to close shared memory file descripter: " << m_path << ": " << strerror(errno) << std::endl;
            std::abort();
        }
    }

    virtual ~shared_ringbuffer()
    {
        if (munmap(m_addr, total_bytes()) == -1)
        {
            std::cout << "Failed to unmap a shared memory: " << strerror(errno) << std::endl;
            std::abort();
        }
        if (m_remove_on_exit && shm_unlink(m_path.c_str()) == -1)
        {
            std::cout << "Failed to unlink a shared memory: " << m_path << ": " << strerror(errno) << std::endl;
            std::abort();
        }
    }
    
    /// @brief The number of blocks.
    size_t block_count() const
    {
        return m_blockcount;
    }
    
    /// @brief The number of points in a block.
    size_t block_size() const
    {
        return m_blocksize;
    }

    /// @brief Total size in bytes.
    size_t total_bytes() const
    {
        return get_bytes(block_size(), block_count());
    }

    /// @brief Block size in bytes.
    size_t block_bytes() const
    {
        return get_bytes(block_size());
    }

    static size_t get_bytes(size_t block_size, size_t nblocks = 1)
    {
        return (sizeof(T) * block_size + sizeof(each_header)) * nblocks;
    }

    each_block& operator [](size_t index)
    {
        return *reinterpret_cast<each_block*>(reinterpret_cast<char*>(m_addr) + block_bytes() * index);
    }

    const each_block& operator [](size_t index) const
    {
        return *reinterpret_cast<const each_block*>(reinterpret_cast<const char*>(m_addr) + block_bytes() * index);
    }

    /// Get an accessor/writer for the current block.
    block_accessor& current_block()
    {
        return m_current;
    }

    block_accessor block(size_t index)
    {
        return block_accessor(this, index);
    }

    /// @brief Clear all blocks.
    void clear()
    {
        memset(m_addr, 0, total_bytes());
    }

    /// @brief Set read done on all blocks.
    void invalidate()
    {
        for (size_t i = 0; i < block_count(); ++i)
        {
            this->operator [](i).head().invalidate();
        }
    }
};

#endif
