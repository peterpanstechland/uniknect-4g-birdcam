#include "camera_frame.hpp"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include <cstring>

static StaticSemaphore_t cameraLockStorage;
static SemaphoreHandle_t const cameraLock = xSemaphoreCreateMutexStatic(&cameraLockStorage);

CameraFrame::~CameraFrame() { heap_caps_free(jpeg.buf); }

bool CameraFrame::capture() {
    xSemaphoreTake(cameraLock, portMAX_DELAY);
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb && fb->len > capacity) {
        size_t size = (fb->len + 4095) & ~size_t(4095);
        auto *buffer = static_cast<uint8_t *>(heap_caps_realloc(
            jpeg.buf, size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
        if (buffer) {
            jpeg.buf = buffer;
            capacity = size;
        }
    }
    bool ok = fb && fb->len && fb->len <= capacity;
    if (ok) {
        uint8_t *buffer = jpeg.buf;
        jpeg = *fb;
        jpeg.buf = buffer;
        memcpy(jpeg.buf, fb->buf, fb->len);
    } else {
        jpeg.len = 0;
    }
    if (fb) esp_camera_fb_return(fb);
    xSemaphoreGive(cameraLock);
    return ok;
}
