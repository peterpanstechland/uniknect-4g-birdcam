#pragma once

#include "esp_camera.h"

// Each consumer owns its JPEG until it is done with inference or transmission.
struct CameraFrame {
    CameraFrame() = default;
    CameraFrame(const CameraFrame &) = delete;
    CameraFrame &operator=(const CameraFrame &) = delete;
    ~CameraFrame();
    bool capture();
    camera_fb_t jpeg{};

private:
    size_t capacity = 0;
};
