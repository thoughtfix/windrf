idf_component_register(SRCS "main.c"
                       PRIV_REQUIRES esp_psram bt esp_wifi esp_event esp_netif nvs_flash esp_timer
                                     esp_ringbuf esp_driver_gpio esp_driver_usb_serial_jtag)
