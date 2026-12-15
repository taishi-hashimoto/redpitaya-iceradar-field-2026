#include "led.hpp"
#include <vector>
#include <iostream>



int main(int argc, char* argv[])
{
    if (argc != 2)
    {
        std::cerr << "Configuration file is needed." << std::endl;
        return EXIT_FAILURE;
    }
    auto conf = rpir::config(argv[1]);
    rpir::led led(conf);
    
    std::vector<rpir::led_operation> op = {
        rpir::led_operation::on(350),
        rpir::led_operation::off(350),
        rpir::led_operation::on(350),
        rpir::led_operation::off(1000),
    };

    led.pattern(3, op.begin(), op.end());


    return 0;
}
