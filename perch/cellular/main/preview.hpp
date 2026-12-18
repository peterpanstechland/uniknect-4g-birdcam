#pragma once
#include "esp_err.h"
#include <cstdint>
#include <cstddef>

esp_err_t start_preview();
void start_usb_preview();

struct BirdSighting { long long age; float score; float candidate; };
struct BirdBox { int x = 0, y = 0, w = 0, h = 0; };
BirdSighting last_sighting();
void preview_init();
void preview_detection(float score, const uint8_t *jpeg, size_t size, BirdBox box,
                       const char *reason, const char *photoId);
void preview_upload(const char *id, const uint8_t *jpeg, size_t size, unsigned score,
                    bool saved, bool restored);
void preview_progress(const char *phase, unsigned chunks = 0);
constexpr size_t statusSize = 1024;
int preview_status(char *json, size_t capacity);
int preview_heartbeat(char *line, size_t capacity);
// A private PSRAM copy, so a slow client cannot block the camera or race an overwrite.
uint8_t *preview_snapshot(bool transfer, const char *key, size_t &size);
