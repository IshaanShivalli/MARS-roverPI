#include "esp_camera.h"
#include "esp_http_server.h"
#include "WiFi.h"
#include "WiFiMulti.h"
#include "esp_arduino_version.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

WiFiMulti wifiMulti;

// Network 1
const char* WIFI_SSID_1 = "daf6net";
const char* WIFI_PASSWORD_1 = "Welcome123!";

// Network 2 (backup)
const char* WIFI_SSID_2 = "Oppo Home 15 2";
const char* WIFI_PASSWORD_2 = "basavanilay";

// AI Thinker ESP32-CAM pinout
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

#define FLASH_LED_PIN 4

// Pace streaming (~12-15 FPS) so the sensor/ESP32 don't spin at 100%
static const TickType_t STREAM_FRAME_DELAY = pdMS_TO_TICKS(75);
static const uint32_t WIFI_CONNECT_TIMEOUT_MS = 6000;

int ledBrightness = 0;

httpd_handle_t camera_httpd = NULL;
httpd_handle_t stream_httpd = NULL;

static const char* STREAM_CONTENT_TYPE =
    "multipart/x-mixed-replace;boundary=frame";

static const char* STREAM_BOUNDARY =
    "\r\n--frame\r\n";

static const char* STREAM_PART =
    "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

// FLASH LED
void setupFlashLED() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcAttach(FLASH_LED_PIN, 5000, 8);
    ledcWrite(FLASH_LED_PIN, 0);
#else
    ledcSetup(7, 5000, 8);
    ledcAttachPin(FLASH_LED_PIN, 7);
    ledcWrite(7, 0);
#endif
}

void setFlashBrightness(int brightness) {
    ledBrightness = constrain(brightness, 0, 255);

#if ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcWrite(FLASH_LED_PIN, ledBrightness);
#else
    ledcWrite(7, ledBrightness);
#endif

    Serial.printf("[CAMERA] LED brightness: %d\n", ledBrightness);
}

// CAMERA INITIALIZATION
bool initializeCamera() {
    camera_config_t config = {};

    config.ledc_channel = LEDC_CHANNEL_0;
    config.ledc_timer = LEDC_TIMER_0;

    config.pin_d0 = Y2_GPIO_NUM;
    config.pin_d1 = Y3_GPIO_NUM;
    config.pin_d2 = Y4_GPIO_NUM;
    config.pin_d3 = Y5_GPIO_NUM;
    config.pin_d4 = Y6_GPIO_NUM;
    config.pin_d5 = Y7_GPIO_NUM;
    config.pin_d6 = Y8_GPIO_NUM;
    config.pin_d7 = Y9_GPIO_NUM;

    config.pin_xclk = XCLK_GPIO_NUM;
    config.pin_pclk = PCLK_GPIO_NUM;
    config.pin_vsync = VSYNC_GPIO_NUM;
    config.pin_href = HREF_GPIO_NUM;

    config.pin_sccb_sda = SIOD_GPIO_NUM;
    config.pin_sccb_scl = SIOC_GPIO_NUM;

    config.pin_pwdn = PWDN_GPIO_NUM;
    config.pin_reset = RESET_GPIO_NUM;

    // 16 MHz clock + higher JPEG quality number (smaller files) helps reduce heat & lag
    config.xclk_freq_hz = 16000000;
    config.pixel_format = PIXFORMAT_JPEG;
    config.frame_size = FRAMESIZE_VGA;
    config.jpeg_quality = 18;
    config.fb_count = 2;
    config.grab_mode = CAMERA_GRAB_LATEST;
    config.fb_location = CAMERA_FB_IN_PSRAM;

    esp_err_t result = esp_camera_init(&config);

    if (result != ESP_OK) {
        Serial.printf("[CAMERA] Initialization failed: 0x%x\n", result);
        return false;
    }

    Serial.println("[CAMERA] Initialized successfully.");

    camera_fb_t* testFrame = esp_camera_fb_get();

    if (testFrame) {
        Serial.printf("[CAMERA] Test capture successful: %u bytes\n", testFrame->len);
        esp_camera_fb_return(testFrame);
    } else {
        Serial.println("[CAMERA] Test capture FAILED.");
        return false;
    }

    return true;
}

// MAIN WEBPAGE
static esp_err_t index_handler(httpd_req_t* request) {
    String page = R"rawliteral(
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MARS Rover Camera</title>
<style>
body {
    margin: 0;
    background: #101820;
    color: white;
    font-family: Arial;
    text-align: center;
}
h2 { padding: 15px; }
img {
    width: 100%;
    max-width: 800px;
}
input { width: 80%; }
</style>
</head>
<body>
<h2>MARS Rover Live Camera</h2>
<img src="http://%IP%:81/stream">
<br><br>
<label>Flash LED Brightness</label>
<br>
<input type="range" min="0" max="255" value="0"
id="brightness" oninput="changeLED(this.value)">
<p id="ledValue">0</p>
<script>
function changeLED(value) {
    document.getElementById("ledValue").innerHTML = value;
    fetch("/control?var=led_intensity&val=" + value);
}
</script>
</body>
</html>
)rawliteral";

    page.replace("%IP%", WiFi.localIP().toString());

    httpd_resp_set_type(request, "text/html");
    return httpd_resp_send(request, page.c_str(), page.length());
}

// CAMERA STATUS
static esp_err_t status_handler(httpd_req_t* request) {
    char response[128];

    snprintf(
        response,
        sizeof(response),
        "{\"camera\":\"online\",\"ip\":\"%s\",\"led\":%d}",
        WiFi.localIP().toString().c_str(),
        ledBrightness
    );

    httpd_resp_set_type(request, "application/json");
    return httpd_resp_send(request, response, HTTPD_RESP_USE_STRLEN);
}

// LED CONTROL
static esp_err_t control_handler(httpd_req_t* request) {
    char query[100];
    char variable[32];
    char value[16];

    if (httpd_req_get_url_query_str(request, query, sizeof(query)) != ESP_OK ||
        httpd_query_key_value(query, "var", variable, sizeof(variable)) != ESP_OK ||
        httpd_query_key_value(query, "val", value, sizeof(value)) != ESP_OK) {
        httpd_resp_send_err(request, HTTPD_400_BAD_REQUEST, "Invalid query");
        return ESP_FAIL;
    }

    if (strcmp(variable, "led_intensity") == 0) {
        setFlashBrightness(atoi(value));
    }

    httpd_resp_set_type(request, "text/plain");
    return httpd_resp_send(request, "OK", HTTPD_RESP_USE_STRLEN);
}

// MJPEG STREAM HANDLER - PORT 81
static esp_err_t stream_handler(httpd_req_t* request) {
    Serial.println("[CAMERA] Stream client connected.");

    esp_err_t result = httpd_resp_set_type(request, STREAM_CONTENT_TYPE);
    if (result != ESP_OK) {
        return result;
    }

    while (true) {
        camera_fb_t* frame = esp_camera_fb_get();

        if (!frame) {
            Serial.println("[CAMERA] Frame capture failed.");
            vTaskDelay(STREAM_FRAME_DELAY);
            continue;
        }

        if (frame->format != PIXFORMAT_JPEG || !frame->buf || frame->len == 0) {
            Serial.println("[CAMERA] Invalid JPEG frame.");
            esp_camera_fb_return(frame);
            vTaskDelay(STREAM_FRAME_DELAY);
            continue;
        }

        char part_header[64];
        int header_length = snprintf(
            part_header,
            sizeof(part_header),
            STREAM_PART,
            frame->len
        );

        result = httpd_resp_send_chunk(request, STREAM_BOUNDARY, strlen(STREAM_BOUNDARY));
        if (result == ESP_OK) {
            result = httpd_resp_send_chunk(request, part_header, header_length);
        }
        if (result == ESP_OK) {
            result = httpd_resp_send_chunk(request, (const char*)frame->buf, frame->len);
        }
        if (result == ESP_OK) {
            result = httpd_resp_send_chunk(request, "\r\n", 2);
        }

        esp_camera_fb_return(frame);

        if (result != ESP_OK) {
            Serial.println("[CAMERA] Stream client disconnected.");
            return ESP_OK;
        }

        // Yield to FreeRTOS & Wi-Fi stack and pace capture to cut heat/congestion
        vTaskDelay(STREAM_FRAME_DELAY);
    }
}

// START HTTP SERVERS
void startCameraServer() {
    httpd_config_t config = HTTPD_DEFAULT_CONFIG();

    config.server_port = 80;
    config.ctrl_port = 32768;
    config.max_uri_handlers = 8;
    config.stack_size = 8192;

    esp_err_t result = httpd_start(&camera_httpd, &config);
    if (result != ESP_OK) {
        Serial.printf("[CAMERA] Port 80 server failed: 0x%x\n", result);
        return;
    }

    httpd_uri_t index_uri = {
        .uri = "/",
        .method = HTTP_GET,
        .handler = index_handler,
        .user_ctx = NULL
    };

    httpd_uri_t status_uri = {
        .uri = "/status",
        .method = HTTP_GET,
        .handler = status_handler,
        .user_ctx = NULL
    };

    httpd_uri_t control_uri = {
        .uri = "/control",
        .method = HTTP_GET,
        .handler = control_handler,
        .user_ctx = NULL
    };

    httpd_register_uri_handler(camera_httpd, &index_uri);
    httpd_register_uri_handler(camera_httpd, &status_uri);
    httpd_register_uri_handler(camera_httpd, &control_uri);

    Serial.println("[CAMERA] Control server started on port 80.");

    config.server_port = 81;
    config.ctrl_port = 32769;

    result = httpd_start(&stream_httpd, &config);
    if (result != ESP_OK) {
        Serial.printf("[CAMERA] Port 81 server failed: 0x%x\n", result);
        return;
    }

    httpd_uri_t stream_uri = {
        .uri = "/stream",
        .method = HTTP_GET,
        .handler = stream_handler,
        .user_ctx = NULL
    };

    result = httpd_register_uri_handler(stream_httpd, &stream_uri);
    if (result != ESP_OK) {
        Serial.printf("[CAMERA] Stream route registration failed: 0x%x\n", result);
        return;
    }

    Serial.println("[CAMERA] Stream server started on port 81.");
}

// WIFI
void connectWiFi() {
    WiFi.mode(WIFI_STA);
    // Allow modem sleep so the ESP32 radio doesn't stay hot when idle
    WiFi.setSleep(true);

    wifiMulti.addAP(WIFI_SSID_1, WIFI_PASSWORD_1);
    wifiMulti.addAP(WIFI_SSID_2, WIFI_PASSWORD_2);

    Serial.print("[WIFI] Connecting");

    while (wifiMulti.run(WIFI_CONNECT_TIMEOUT_MS) != WL_CONNECTED) {
        Serial.print(".");
        delay(250);
    }

    Serial.println("\n[WIFI] Connected.");
    Serial.print("[WIFI] SSID: ");
    Serial.println(WiFi.SSID());
    Serial.print("[WIFI] IP: ");
    Serial.println(WiFi.localIP());
}

// SETUP
void setup() {
    Serial.begin(115200);
    delay(500);

    Serial.println("\nMARS ROVER ESP32-CAM");

    setupFlashLED();

    if (!initializeCamera()) {
        Serial.println("[CAMERA] Restarting...");
        delay(3000);
        ESP.restart();
    }

    connectWiFi();
    startCameraServer();

    Serial.println("\nCAMERA READY");
    Serial.print("Webpage: http://");
    Serial.println(WiFi.localIP());

    Serial.print("Stream: http://");
    Serial.print(WiFi.localIP());
    Serial.println(":81/stream");
}

void loop() {
    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("[WIFI] Disconnected. Reconnecting...");
        if (wifiMulti.run(WIFI_CONNECT_TIMEOUT_MS) == WL_CONNECTED) {
            Serial.print("[WIFI] Reconnected to: ");
            Serial.println(WiFi.SSID());
            Serial.print("[WIFI] New IP: ");
            Serial.println(WiFi.localIP());
        }
    }

    delay(1000);
}