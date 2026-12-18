#include "coco_detect.hpp"
#include "bird_gate.hpp"
#include "camera_frame.hpp"
#include "preview.hpp"
#include "dl_image_jpeg.hpp"
#include "driver/uart.h"
#include "esp_camera.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_rom_crc.h"
#include "esp_timer.h"
#include "nvs_flash.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include <algorithm>
#include <cstdio>
#include <cstring>

static constexpr auto cameraUart = UART_NUM_1;
// A single NVS blob binds the exact bytes, ID and score across resets.
struct PendingPhoto {
    uint32_t boot, sequence, score, length, checksum;
    uint8_t jpeg[96000];
};

// v1 had no person or temporal filter. Never auto-publish those unreviewed frames.
static constexpr char pendingKey[] = "photo_v2";

static bool restore_photo(nvs_handle_t store, PendingPhoto &photo) {
    size_t bytes = sizeof photo;
    esp_err_t err = nvs_get_blob(store, pendingKey, &photo, &bytes);
    if (err == ESP_ERR_NVS_NOT_FOUND) return false;
    if (err != ESP_OK) {
        ESP_LOGE("bird", "pending photo read failed: %s", esp_err_to_name(err));
        return false;
    }
    if (bytes < offsetof(PendingPhoto, jpeg) || photo.length < 4 ||
        photo.length > sizeof photo.jpeg || bytes != offsetof(PendingPhoto, jpeg) + photo.length ||
        photo.score < 650 || photo.score > 1000 ||
        esp_rom_crc32_le(0, photo.jpeg, photo.length) != photo.checksum) {
        ESP_LOGE("bird", "invalid pending photo");
        return false;
    }
    return true;
}

static void init_camera() {
    camera_config_t cfg = {};
    cfg.pin_pwdn = -1; cfg.pin_reset = -1; cfg.pin_xclk = 10;
    cfg.pin_sccb_sda = 40; cfg.pin_sccb_scl = 39;
    cfg.pin_d0 = 15; cfg.pin_d1 = 17; cfg.pin_d2 = 18; cfg.pin_d3 = 16;
    cfg.pin_d4 = 14; cfg.pin_d5 = 12; cfg.pin_d6 = 11; cfg.pin_d7 = 48;
    cfg.pin_vsync = 38; cfg.pin_href = 47; cfg.pin_pclk = 13;
    cfg.ledc_timer = LEDC_TIMER_0; cfg.ledc_channel = LEDC_CHANNEL_0;
    cfg.xclk_freq_hz = 20000000;
    cfg.pixel_format = PIXFORMAT_JPEG;
    cfg.frame_size = FRAMESIZE_VGA;
    cfg.jpeg_quality = 14;
    cfg.fb_count = 2;
    cfg.fb_location = CAMERA_FB_IN_PSRAM;
    cfg.grab_mode = CAMERA_GRAB_LATEST;
    ESP_ERROR_CHECK(esp_camera_init(&cfg));
    ESP_LOGI("bird", "camera ready, sensor PID 0x%04x", esp_camera_sensor_get()->id.PID);
}

static void init_link() {
    uart_config_t cfg = {};
    cfg.baud_rate = 115200;
    cfg.data_bits = UART_DATA_8_BITS;
    cfg.parity = UART_PARITY_DISABLE;
    cfg.stop_bits = UART_STOP_BITS_1;
    cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
    cfg.source_clk = UART_SCLK_DEFAULT;
    ESP_ERROR_CHECK(uart_driver_install(cameraUart, 1024, 0, 0, nullptr, 0));
    ESP_ERROR_CHECK(uart_param_config(cameraUart, &cfg));
    ESP_ERROR_CHECK(uart_set_pin(cameraUart, 43, 44, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
}

static BirdBox crop_for_bird(dl::image::img_t &image, const dl::detect::result_t *candidate, unsigned tile) {
    int width = image.width, height = image.height;
    int side = std::min({320, width, height});
    const int columns[] = {1, 0, 2, 1, 0, 2};
    int x = columns[tile % 6] * (width - side) / 2;
    int y = (tile % 6 >= 3) ? height - side : 0;
    if (candidate && candidate->box.size() == 4) {
        const auto &box = candidate->box;
        int extent = std::max(box[2] - box[0], box[3] - box[1]);
        side = std::clamp(extent + extent / 2, side, std::min(width, height));
        x = std::clamp((box[0] + box[2] - side) / 2, 0, width - side);
        y = std::clamp((box[1] + box[3] - side) / 2, 0, height - side);
    }
    // The RGB decode is disposable. Compact rows forwards; the original JPEG stays intact.
    auto *pixels = static_cast<uint8_t *>(image.data);
    for (int row = 0; row < side; ++row)
        memmove(pixels + row * side * 3, pixels + ((y + row) * width + x) * 3, side * 3);
    image.width = image.height = side;
    return {x, y, side, side};
}

static BirdBox region_of(const dl::detect::result_t *obj, BirdBox origin) {
    if (!obj || obj->box.size() != 4) return {};
    const auto &b = obj->box;
    int x = std::clamp<int>(b[0], 0, origin.w), y = std::clamp<int>(b[1], 0, origin.h);
    return {origin.x + x, origin.y + y, std::clamp<int>(b[2], x, origin.w) - x,
            std::clamp<int>(b[3], y, origin.h) - y};
}

static float detect_bird(COCODetect &detector, camera_fb_t *frame, bool report, unsigned tile, BirdBox &box, bool &person) {
    int64_t start = esp_timer_get_time();
    dl::image::jpeg_img_t jpeg = {.data = frame->buf, .data_len = frame->len};
    auto image = dl::image::sw_decode_jpeg(jpeg, dl::image::DL_IMAGE_PIX_TYPE_RGB888);
    if (!image.data) {
        if (report) ESP_LOGW("bird", "could not decode camera JPEG");
        return -1;
    }
    auto &results = detector.run(image);
    person = has_person(results);
    const auto *candidate = best_bird(results);
    float full = candidate ? candidate->score : 0, best = full;
    box = region_of(candidate, {0, 0, int(frame->width), int(frame->height)});
    if (full < birdUploadThreshold) {
        BirdBox origin = crop_for_bird(image, candidate, tile);
        auto &localResults = detector.run(image);
        person = person || has_person(localResults);
        const auto *local = best_bird(localResults);
        if (local && local->score > best) {
            best = local->score;
            box = region_of(local, origin);
        }
    }
    if (report || best >= birdUploadThreshold) {
        ESP_LOGI("bird", "inference %ux%u JPEG %u bytes, %ld ms, full bird %.3f, best bird %.3f",
                 (unsigned)frame->width, (unsigned)frame->height, (unsigned)frame->len,
                 (long)((esp_timer_get_time() - start) / 1000), full, best);
    }
    heap_caps_free(image.data);
    return best;
}

// The gateway pulls bounded chunks, so even a slow 4G upload cannot overrun its UART.
// Only the frame that passed inference is available during this exchange.
enum class Transfer { Accepted, Dropped, Timeout };

static Transfer send_positive(const PendingPhoto &photo, const char *id) {
    char offer[96], received[64];
    snprintf(offer, sizeof offer, "BIRD %s %u %08lx %u\n", id, (unsigned)photo.length,
             (unsigned long)photo.checksum, (unsigned)photo.score);
    int64_t deadline = esp_timer_get_time() + 90000000;
    int64_t nextOffer = 0;
    size_t used = 0;
    bool discard = false;
    while (esp_timer_get_time() < deadline) {
        int64_t now = esp_timer_get_time();
        if (now >= nextOffer) {
            uart_write_bytes(cameraUart, offer, strlen(offer));
            nextOffer = now + 3000000;
        }
        char c;
        if (uart_read_bytes(cameraUart, &c, 1, pdMS_TO_TICKS(50)) != 1) continue;
        if (c != '\n') {
            if (c != '\r') {
                if (used + 1 < sizeof received && c >= 32 && c <= 126) received[used++] = c;
                else discard = true;
            }
            continue;
        }
        received[used] = '\0';
        used = 0;
        if (discard) { discard = false; continue; }
        char op[6], requestId[20], extra;
        unsigned offset;
        if (sscanf(received, "%5s %19s", op, requestId) != 2 || strcmp(requestId, id)) continue;
        if (!strcmp(op, "DONE")) return Transfer::Accepted;
        if (!strcmp(op, "DROP")) return Transfer::Dropped;
        if (strcmp(op, "GET") || sscanf(received, "%*s %*s %u %c", &offset, &extra) != 1 ||
            offset >= photo.length || offset % 384) continue;
        size_t count = std::min<size_t>(384, photo.length - offset);
        char header[64];
        uint32_t chunkCrc = esp_rom_crc32_le(0, photo.jpeg + offset, count);
        int n = snprintf(header, sizeof header, "DATA %s %u %u %08lx\n", id, offset,
                         (unsigned)count, (unsigned long)chunkCrc);
        uart_write_bytes(cameraUart, header, n);
        uart_write_bytes(cameraUart, photo.jpeg + offset, count);
        preview_progress("sending", offset / 384 + 1);
        // Leave the wire quiet after a chunk until the next request or offer.
        nextOffer = esp_timer_get_time() + 3000000;
        deadline = esp_timer_get_time() + 90000000;
    }
    return Transfer::Timeout;
}

// One pending original JPEG. Gateway retries and cooldown do not pause inference.
static SemaphoreHandle_t uploadIdle;
static TaskHandle_t uploadWorker;
static PendingPhoto *pending;
static uint32_t boot, seq;
static int64_t nextStatus;
static void send_status_if_due() {
    if (esp_timer_get_time() < nextStatus) return;
    char line[84];
    int n = preview_heartbeat(line, sizeof line);
    if (n) {
        uart_write_bytes(cameraUart, line, n);
        nextStatus = esp_timer_get_time() + 120000000LL;
    }
}
static void photo_name(char (&id)[20]) {
    snprintf(id, sizeof id, "%08lx-%08lx", (unsigned long)pending->boot,
             (unsigned long)pending->sequence);
}

static void upload_photos(void *) {
    boot = esp_random();
    nvs_handle_t store = 0;
    esp_err_t err = nvs_flash_init_partition("outbox");
    if (err == ESP_OK) err = nvs_open_from_partition("outbox", "bird", NVS_READWRITE, &store);
    bool persistent = err == ESP_OK;
    if (!persistent) ESP_LOGE("bird", "RAM-only uploads: %s", esp_err_to_name(err));
    bool restored = persistent && restore_photo(store, *pending);
    while (true) {
        // Only release the producer after recovery has checked the previous boot.
        bool saved = restored;
        if (!restored) {
            xSemaphoreGive(uploadIdle);
            while (!ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(2000))) send_status_if_due();
            pending->checksum = esp_rom_crc32_le(0, pending->jpeg, pending->length);
            if (persistent) {
                size_t bytes = offsetof(PendingPhoto, jpeg) + pending->length;
                err = nvs_set_blob(store, pendingKey, pending, bytes);
                if (err == ESP_OK) err = nvs_commit(store);
                saved = err == ESP_OK;
                if (err != ESP_OK) ESP_LOGE("bird", "photo save failed: %s", esp_err_to_name(err));
            }
        }
        char id[20];
        photo_name(id);
        preview_upload(id, pending->jpeg, pending->length, pending->score, saved, restored);
        ESP_LOGI("bird", "%s %s score %u/1000", restored ? "restored" : "offering",
                 id, (unsigned)pending->score);
        Transfer result = send_positive(*pending, id);
        while (result == Transfer::Timeout) {
            preview_progress("retrying");
            ESP_LOGW("bird", "%s gateway timeout, retrying", id);
            vTaskDelay(pdMS_TO_TICKS(3000));
            result = send_positive(*pending, id);
        }
        restored = false;
        if (persistent) {
            err = nvs_erase_key(store, pendingKey);
            if (err == ESP_OK) err = nvs_commit(store);
            if (err != ESP_OK && err != ESP_ERR_NVS_NOT_FOUND)
                ESP_LOGE("bird", "pending photo cleanup failed: %s", esp_err_to_name(err));
        }
        bool accepted = result == Transfer::Accepted;
        ESP_LOGI("bird", "%s gateway %s", id, accepted ? "accepted" : "dropped");
        preview_progress(accepted ? "cooldown" : "dropped");
        send_status_if_due();
        vTaskDelay(pdMS_TO_TICKS(accepted ? 30000 : 3000));
        if (accepted) preview_progress("accepted");
    }
}

static void record_frame(const camera_fb_t &frame, float score, BirdBox box, Gate gate) {
    const char *reason = "none";
    char id[20] = {};
    if (score >= birdUploadThreshold) {
        if (gate == Gate::Person) reason = "person";
        else if (gate != Gate::Allow) reason = "confirm";
        else if (!uploadWorker) reason = "disabled";
        else if (frame.len > sizeof pending->jpeg) reason = "oversize";
        else if (!xSemaphoreTake(uploadIdle, 0)) reason = "busy";
        else {
            pending->boot = boot;
            pending->sequence = ++seq;
            memcpy(pending->jpeg, frame.buf, frame.len);
            pending->length = frame.len;
            pending->score = static_cast<uint32_t>(score * 1000);
            photo_name(id);
            reason = "offered";
        }
    }
    preview_detection(score, frame.buf, frame.len, box, reason, id);
    if (id[0]) xTaskNotifyGive(uploadWorker);
}

static void observe(void *) {
    COCODetect detector(COCODetect::YOLO11N_320_S8_V1);
    CameraFrame capture;
    uint32_t tile = 0;
    Confirmation confirmation;
    int64_t nextReport = 0;
    while (true) {
        bool captured = capture.capture();
        int64_t now = esp_timer_get_time();
        bool report = now >= nextReport;
        if (report) nextReport = now + 10000000;
        if (captured) {
            camera_fb_t *frame = &capture.jpeg;
            BirdBox box;
            bool person = false;
            float score = detect_bird(detector, frame, report, tile++, box, person);
            Gate gate = confirmation.assess(score, person, box.x, box.y, box.w, box.h, esp_timer_get_time());
            record_frame(*frame, score, box, gate);
        } else {
            confirmation = {};
            preview_detection(-1, nullptr, 0, {}, "none", "");
            if (report) ESP_LOGW("bird", "camera did not return a frame");
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

extern "C" void app_main() {
    init_link();
    init_camera();
    preview_init();
    start_usb_preview();
    esp_err_t preview = start_preview();
    if (preview != ESP_OK) ESP_LOGE("bird", "preview unavailable: %s", esp_err_to_name(preview));
    pending = static_cast<PendingPhoto *>(heap_caps_malloc(sizeof(PendingPhoto), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    uploadIdle = xSemaphoreCreateBinary();
    if (!pending || !uploadIdle || xTaskCreate(upload_photos, "bird_upload", 6144, nullptr,
                                              2, &uploadWorker) != pdPASS)
        ESP_LOGE("bird", "gateway upload unavailable");
    // Keep the long-running detector off the core handling the radio and camera DMA.
    ESP_ERROR_CHECK(xTaskCreatePinnedToCore(observe, "bird_detect", 12288, nullptr, 1,
                                            nullptr, 1) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
}
