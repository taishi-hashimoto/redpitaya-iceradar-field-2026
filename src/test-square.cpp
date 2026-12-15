#include <fstream>
#include <iostream>
#include <string>
#define DAC_BUFFER_SIZE (16 * 1024)
#define RP_OK 0


int synthesis_square(float frequency, float riseTime, float fallTime, float *data_out, uint16_t buffSize) {

    float period_us = 1000000.0 / frequency;
    uint16_t riseTimeSamples = (uint16_t) (riseTime / period_us * buffSize);
    if (riseTimeSamples == 0) riseTimeSamples = 1;
    uint16_t fallTimeSamples = (uint16_t) (fallTime / period_us * buffSize);
    if (fallTimeSamples == 0) fallTimeSamples = 1;

    for(int unsigned i = 0; i < DAC_BUFFER_SIZE; i++) {
        int unsigned x = (i % buffSize);
        if ( x < riseTimeSamples / 2) {
            data_out[i] = (float) x / ((float) riseTimeSamples / 2.0f);
        } else if (x < (buffSize - fallTimeSamples) / 2) {
            data_out[i] = 1.0f;
        } else if (x < (buffSize + fallTimeSamples) / 2) {
            if (fallTimeSamples > 1){
                data_out[i] = 1.0f - 2.0f * (float) (x - (buffSize - fallTimeSamples) / 2.0f) / ((float) fallTimeSamples);
                if (data_out[i] > 1){
                    data_out[i] = 1;
                }
            }else{
                data_out[i] = 0;
            }
        } else if (x < buffSize - (riseTimeSamples / 2)) {
            data_out[i] = - 1.0f;
        } else {
            data_out[i] = - 1.0f + (float) (x - (buffSize - (riseTimeSamples / 2.0f))) / ((float) riseTimeSamples / 2.0f);
        }
    }

    return RP_OK;
}

int main(int argc, char* argv[]) {
    // frequency, rise_time, fall_time [, path]
    // all in float
    std::string path = "/tmp/rpir-waveform-square.bin";
    if (argc < 4)
    {
        std::cerr << "Error: frequency, rise_time, float_time [, path] must be specified." << std::endl;
        return 1;
    }
    float frequency = std::strtof(argv[1], NULL);
    float rise_time = std::strtof(argv[2], NULL);
    float fall_time = std::strtof(argv[3], NULL);
    if (argc > 4)
    {
        // path is also spedified.
        path = argv[4];
    }
    float buf[DAC_BUFFER_SIZE];
    synthesis_square(frequency, rise_time, fall_time, buf, DAC_BUFFER_SIZE);
    std::ofstream ofs(path, std::ios::binary | std::ios::out);
    ofs.write(reinterpret_cast<const char*>(buf), sizeof(buf));
    return 0;
}
