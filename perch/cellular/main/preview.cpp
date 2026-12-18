#include "preview.hpp"
#include "bird_gate.hpp"
#include "camera_frame.hpp"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_event.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#include "lwip/sockets.h"
#include <cstdio>
#include <cstring>

static const char *tag = "preview";
extern const char page[] asm("_binary_preview_html_start");
static SemaphoreHandle_t viewerSlots;
static esp_err_t status(httpd_req_t *req) {
    char json[statusSize];
    int n = preview_status(json, sizeof json);
    if (!n) return httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "Status too large");
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_send(req, json, n);
}

static esp_err_t snapshot(httpd_req_t *req) {
    char query[48], key[20];
    bool transfer = !strncmp(req->uri, "/transfer.jpg", 13);
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    if (httpd_req_get_url_query_str(req, query, sizeof query) != ESP_OK ||
        httpd_query_key_value(query, "v", key, sizeof key) != ESP_OK)
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Missing key");
    size_t len;
    uint8_t *buf = preview_snapshot(transfer, key, len);
    if (!buf) return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "Photo superseded");
    httpd_resp_set_type(req, "image/jpeg");
    esp_err_t result = httpd_resp_send(req, (const char *)buf, len);
    heap_caps_free(buf);
    return result;
}

static esp_err_t single_frame(httpd_req_t *req) {
    CameraFrame frame;
    if (!frame.capture()) {
        httpd_resp_set_status(req, "503 Service Unavailable");
        return httpd_resp_sendstr(req, "Camera busy");
    }
    auto sighting = last_sighting();
    char age[24], confidence[12], candidate[12];
    snprintf(age, sizeof age, "%lld", sighting.age);
    snprintf(confidence, sizeof confidence, "%.2f", sighting.score);
    snprintf(candidate, sizeof candidate, "%.4f", sighting.candidate);
    httpd_resp_set_hdr(req, "X-Bird-Candidate", candidate);
    httpd_resp_set_hdr(req, "X-Bird-Age", age);
    httpd_resp_set_hdr(req, "X-Bird-Score", confidence);
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_set_type(req, "image/jpeg");
    return httpd_resp_send(req, (const char *)frame.jpeg.buf, frame.jpeg.len);
}

static esp_err_t index_page(httpd_req_t *req) {
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_sendstr(req, page);
}

static void stream_frames(httpd_req_t *req) {
    CameraFrame frame;
    // Send short MIME boundary and length fields promptly on the local Wi-Fi link.
    int noDelay = 1;
    setsockopt(httpd_req_to_sockfd(req), IPPROTO_TCP, TCP_NODELAY, &noDelay, sizeof noDelay);
    httpd_resp_set_type(req, "multipart/x-mixed-replace; boundary=birdframe");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_set_hdr(req, "Connection", "close");
    const char *separator = "";
    while (frame.capture()) {
        char header[100];
        int n = snprintf(header, sizeof header,
                         "%s--birdframe\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n",
                         separator, (unsigned)frame.jpeg.len);
        if (httpd_resp_send_chunk(req, header, n) != ESP_OK ||
            httpd_resp_send_chunk(req, (const char *)frame.jpeg.buf, frame.jpeg.len) != ESP_OK) break;
        separator = "\r\n";
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

static void stream_worker(void *arg) {
    auto *req = static_cast<httpd_req_t *>(arg);
    auto server = req->handle;
    int socket = httpd_req_to_sockfd(req);
    stream_frames(req);
    httpd_req_async_handler_complete(req);
    httpd_sess_trigger_close(server, socket);
    xSemaphoreGive(viewerSlots);
    vTaskDelete(nullptr);
}

static esp_err_t open_stream(httpd_req_t *req) {
    if (!xSemaphoreTake(viewerSlots, 0)) {
        httpd_resp_set_status(req, "503 Service Unavailable");
        return httpd_resp_sendstr(req, "Both viewers are in use");
    }
    httpd_req_t *copy = nullptr;
    esp_err_t result = httpd_req_async_handler_begin(req, &copy);
    if (result == ESP_OK && xTaskCreate(stream_worker, "camera_stream", 4096, copy,
                                         4, nullptr) == pdPASS) return ESP_OK;
    if (copy) httpd_req_async_handler_complete(copy);
    xSemaphoreGive(viewerSlots);
    httpd_resp_set_status(req, "503 Service Unavailable");
    return httpd_resp_sendstr(req, "Stream unavailable");
}

static esp_err_t ap_password(char (&password)[17]) {
    nvs_handle_t handle;
    ESP_RETURN_ON_ERROR(nvs_open("bird_preview", NVS_READWRITE, &handle), tag, "open settings");
    size_t size = sizeof password;
    esp_err_t err = nvs_get_str(handle, "password", password, &size);
    if (err == ESP_ERR_NVS_NOT_FOUND) {
        uint8_t random[8];
        esp_fill_random(random, sizeof random);
        for (size_t i = 0; i < sizeof random; ++i)
            snprintf(password + 2 * i, 3, "%02x", random[i]);
        err = nvs_set_str(handle, "password", password);
        if (err == ESP_OK) err = nvs_commit(handle);
    }
    nvs_close(handle);
    return err;
}

esp_err_t start_preview() {
    ESP_RETURN_ON_ERROR(nvs_flash_init(), tag, "NVS init");
    ESP_RETURN_ON_ERROR(esp_netif_init(), tag, "network init");
    ESP_RETURN_ON_ERROR(esp_event_loop_create_default(), tag, "event loop");
    auto *ap = esp_netif_create_default_wifi_ap();
    if (!ap) return ESP_ERR_NO_MEM;
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_RETURN_ON_ERROR(esp_wifi_init(&init), tag, "radio init");
    ESP_RETURN_ON_ERROR(esp_wifi_set_storage(WIFI_STORAGE_RAM), tag, "Wi-Fi storage");
    ESP_RETURN_ON_ERROR(esp_wifi_set_mode(WIFI_MODE_AP), tag, "AP mode");
    uint8_t mac[6];
    ESP_RETURN_ON_ERROR(esp_wifi_get_mac(WIFI_IF_AP, mac), tag, "AP address");
    char password[17];
    ESP_RETURN_ON_ERROR(ap_password(password), tag, "AP password");
    wifi_config_t config = {};
    snprintf((char *)config.ap.ssid, sizeof config.ap.ssid, "BirdCam-%02X%02X", mac[4], mac[5]);
    memcpy(config.ap.password, password, sizeof password);
    config.ap.channel = 6;
    config.ap.max_connection = 3;
    config.ap.authmode = WIFI_AUTH_WPA2_PSK;
    ESP_RETURN_ON_ERROR(esp_wifi_set_config(WIFI_IF_AP, &config), tag, "AP config");
    ESP_RETURN_ON_ERROR(esp_wifi_set_bandwidth(WIFI_IF_AP, WIFI_BW_HT20), tag, "AP bandwidth");
    ESP_RETURN_ON_ERROR(esp_wifi_start(), tag, "AP start");
    viewerSlots = xSemaphoreCreateCounting(2, 2);
    if (!viewerSlots) return ESP_ERR_NO_MEM;
    httpd_handle_t server = nullptr;
    httpd_config_t http = HTTPD_DEFAULT_CONFIG();
    http.stack_size = 7168;
    http.max_open_sockets = 6;
    http.lru_purge_enable = true;
    http.send_wait_timeout = 2;
    ESP_RETURN_ON_ERROR(httpd_start(&server, &http), tag, "HTTP start");
    const httpd_uri_t routes[] = {
        {.uri = "/", .method = HTTP_GET, .handler = index_page, .user_ctx = nullptr},
        {.uri = "/status", .method = HTTP_GET, .handler = status, .user_ctx = nullptr},
        {.uri = "/bird.jpg", .method = HTTP_GET, .handler = snapshot, .user_ctx = nullptr},
        {.uri = "/transfer.jpg", .method = HTTP_GET, .handler = snapshot, .user_ctx = nullptr},
        {.uri = "/frame.jpg", .method = HTTP_GET, .handler = single_frame, .user_ctx = nullptr},
        {.uri = "/stream.mjpg", .method = HTTP_GET, .handler = open_stream, .user_ctx = nullptr},
    };
    for (const auto &route : routes)
        ESP_RETURN_ON_ERROR(httpd_register_uri_handler(server, &route), tag, "HTTP route");
    esp_netif_ip_info_t ip;
    ESP_RETURN_ON_ERROR(esp_netif_get_ip_info(ap, &ip), tag, "AP IP");
    ESP_LOGI(tag, "SSID=%s password=%s http://" IPSTR "/", (char *)config.ap.ssid, password, IP2STR(&ip.ip));
    return ESP_OK;
}
