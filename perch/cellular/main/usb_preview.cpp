#include "camera_frame.hpp"
#include "preview.hpp"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_rom_crc.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mbedtls/base64.h"
#include <cstdio>
#include <cstring>
#include <unistd.h>

static void emit_jpeg(const uint8_t *data, size_t length, const char *id) {
    size_t encodedSize = 4 * ((length + 2) / 3);
    constexpr size_t headerSpace = 144;
    auto *packet = static_cast<unsigned char *>(heap_caps_malloc(
        headerSpace + encodedSize + 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (!packet) return;
    auto bird = last_sighting();
    uint32_t crc = esp_rom_crc32_le(0, data, length);
    int header = snprintf((char *)packet, headerSpace,
                          "\n@BIRDCANDIDATE %s %.4f\n@BIRDFRAME %s %u %08lx %lld %.2f ",
                          id, bird.candidate, id, (unsigned)length, (unsigned long)crc, bird.age, bird.score);
    size_t written = 0;
    if (mbedtls_base64_encode(packet + header, encodedSize + 1, &written, data, length) == 0) {
        packet[header + written] = '\n';
        // A single console write keeps regular log lines outside the encoded frame.
        write(STDOUT_FILENO, packet, header + written + 1);
    }
    heap_caps_free(packet);
}

static void usb_requests(void *) {
    CameraFrame frame;
    char input[52];
    size_t used = 0;
    bool discard = false;
    while (true) {
        char bytes[64];
        ssize_t count = read(STDIN_FILENO, bytes, sizeof bytes);
        for (ssize_t i = 0; i < count; ++i) {
            char ch = bytes[i];
            if (ch == '\n' || ch == '\r') {
                input[used] = '\0';
                if (!discard && used >= 13 && input[4] == ' ' &&
                    strspn(input + 5, "0123456789abcdef") == 8) {
                    input[13] = 0;
                    const char *id = input + 5;
                    if (used == 13 && !memcmp(input, "VIEW", 4)) {
                        if (frame.capture()) emit_jpeg(frame.jpeg.buf, frame.jpeg.len, id);
                    } else if (used == 13 && !memcmp(input, "STAT", 4)) {
                        char json[statusSize];
                        if (preview_status(json, sizeof json))
                            printf("\n@BIRDSTATUS %s %s\n", id, json);
                    } else if (used > 14 && (!memcmp(input, "SHOT", 4) || !memcmp(input, "LAST", 4))) {
                        size_t length;
                        auto *jpeg = preview_snapshot(input[0] == 'S', input + 14, length);
                        if (jpeg) {
                            emit_jpeg(jpeg, length, id);
                            heap_caps_free(jpeg);
                        } else printf("\n@BIRDMISS %s\n", id);
                    }
                }
                used = 0;
                discard = false;
            } else if (used < sizeof input - 1) input[used++] = ch;
            else discard = true;
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

void start_usb_preview() {
    if (xTaskCreate(usb_requests, "usb_view", 6144, nullptr, 3, nullptr) != pdPASS)
        ESP_LOGE("bird", "USB preview unavailable");
}
