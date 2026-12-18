#include "preview.hpp"
#include "bird_gate.hpp"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include <cstdio>
#include <cstring>
#include <algorithm>

namespace {
StaticSemaphore_t lockStorage;
SemaphoreHandle_t lock;
struct Guard {
    Guard() { xSemaphoreTake(lock, portMAX_DELAY); }
    ~Guard() { xSemaphoreGive(lock); }
};
struct Photo {
    char key[20]{};
    uint8_t *data = nullptr;
    size_t size = 0;
    void set(const char *label, const uint8_t *buf, size_t len) {
        snprintf(key, sizeof key, "%s", label);
        size = 0;
        if (!buf || !len || len > 196608) return;
        auto *p = static_cast<uint8_t *>(heap_caps_realloc(data, len, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
        if (p) {
            data = p;
            memcpy(data, buf, len);
            size = len;
        }
    }
} hit, previous, outgoing;
long long inferred = 0, detected = 0, changed = 0;
float live = -1, confidence = 0;
unsigned frames = 0, hits = 0, ticket = 0, parts = 0, total = 0, sentScore = 0;
BirdBox box;
char match[20]{};
const char *reason = "none", *phase = "idle";
bool persisted = false, recovered = false;
long long age(long long when) {
    return when ? (esp_timer_get_time() - when) / 1000000 : -1LL;
}
const char *boolean(bool x) { return x ? "true" : "false"; }
}

void preview_init() {
    lock = xSemaphoreCreateMutexStatic(&lockStorage);
    ticket = esp_random();
}

void preview_detection(float score, const uint8_t *jpeg, size_t len, BirdBox region,
                       const char *action, const char *id) {
    Guard g;
    inferred = esp_timer_get_time();
    live = score;
    if (score < 0) return;
    ++frames;
    if (score < birdUploadThreshold) return;
    detected = inferred;
    ++hits;
    confidence = score;
    box = region;
    reason = action;
    if (!strcmp(action, "busy")) {
        if (!strcmp(phase, "cooldown")) reason = "cooldown";
        else if (!strcmp(phase, "waiting") || !strcmp(phase, "sending") ||
                 !strcmp(phase, "retrying")) reason = "pending";
    }
    snprintf(match, sizeof match, "%s", id);
    char key[12];
    snprintf(key, sizeof key, "%08x", ++ticket);
    // A portal may issue GET after a newer inference, especially over USB.
    std::swap(hit, previous);
    hit.set(key, jpeg, len);
}

BirdSighting last_sighting() {
    Guard g;
    return {age(detected), confidence, live};
}

void preview_upload(const char *id, const uint8_t *jpeg, size_t size, unsigned score,
                    bool saved, bool restored) {
    Guard g;
    outgoing.set(id, jpeg, size);
    sentScore = score;
    persisted = saved;
    recovered = restored;
    total = (size + 383) / 384;
    parts = 0;
    phase = "waiting";
    changed = esp_timer_get_time();
}

void preview_progress(const char *state, unsigned chunks) {
    Guard g;
    phase = state;
    if (chunks) parts = std::min(chunks, total);
    changed = esp_timer_get_time();
}

int preview_status(char *json, size_t cap) {
    Guard g;
    int n = snprintf(json, cap,
        "{\"v\":2,\"positive\":%s,\"age\":%lld,\"score\":%.4f,\"candidate\":%.4f,\"threshold\":%.3f,"
        "\"inferenceAge\":%lld,\"frames\":%u,\"hits\":%u,\"hit\":\"%s\","
        "\"box\":[%d,%d,%d,%d],\"reason\":\"%s\",\"match\":\"%s\","
        "\"transfer\":{\"id\":\"%s\",\"phase\":\"%s\",\"score\":%u,"
        "\"parts\":%u,\"total\":%u,\"age\":%lld,\"saved\":%s,\"restored\":%s,\"image\":%s}}",
        boolean(live >= birdUploadThreshold), age(detected), confidence, live, birdUploadThreshold, age(inferred), frames, hits,
        hit.size ? hit.key : "", box.x, box.y, box.w, box.h, reason, match,
        outgoing.key, phase, sentScore, parts, total, age(changed), boolean(persisted),
        boolean(recovered), boolean(outgoing.size));
    return n > 0 && size_t(n) < cap ? n : 0;
}

int preview_heartbeat(char *line, size_t cap) {
    Guard g;
    if (!inferred) return 0;
    // Scores in thousandths. -1 means that no recent usable inference was available.
    int sample = live < 0 || age(inferred) > 30 ? -1 : int(live * 1000);
    int n = snprintf(line, cap, "BSTAT %u %u %d %d %lld\n", frames, hits, sample,
                     int(confidence * 1000), age(detected));
    return n > 0 && size_t(n) < cap ? n : 0;
}

uint8_t *preview_snapshot(bool transfer, const char *key, size_t &size) {
    Guard g;
    Photo &p = transfer ? outgoing : (strcmp(hit.key, key) == 0 ? hit : previous);
    size = 0;
    if (!p.size || strcmp(p.key, key)) return nullptr;
    auto *copy = static_cast<uint8_t *>(heap_caps_malloc(p.size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (copy) {
        memcpy(copy, p.data, p.size);
        size = p.size;
    }
    return copy;
}
