idf_component_register(SRCS "bird_camera.cpp" "camera_frame.cpp" "preview.cpp" "sightings.cpp" "usb_preview.cpp"
                       INCLUDE_DIRS "." EMBED_TXTFILES "preview.html"
                       REQUIRES esp_driver_uart esp_timer esp_http_server esp_wifi esp_netif nvs_flash mbedtls)
