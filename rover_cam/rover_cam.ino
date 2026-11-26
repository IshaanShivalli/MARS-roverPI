
#include "esp_camera.h"
#include "esp_http_server.h"
#include "WiFi.h"
#include "esp_arduino_version.h"


// ========================================================
// WIFI CONFIGURATION
// ========================================================

const char* WIFI_SSID = "daf6net";
const char* WIFI_PASSWORD = "Welcome123!";


// ========================================================
// AI THINKER ESP32-CAM PIN CONFIGURATION
// ========================================================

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


// ========================================================
// FLASH LED
// AI THINKER ESP32-CAM FLASH LED = GPIO 4
// ========================================================

#define FLASH_LED_PIN 4

int ledBrightness = 0;


// ========================================================
// HTTP SERVER HANDLES
// ========================================================

httpd_handle_t camera_httpd = NULL;

httpd_handle_t stream_httpd = NULL;


// ========================================================
// MJPEG STREAM CONFIGURATION
// ========================================================

static const char* STREAM_CONTENT_TYPE =
    "multipart/x-mixed-replace;boundary=frame";

static const char* STREAM_BOUNDARY =
    "\r\n--frame\r\n";

static const char* STREAM_PART =
    "Content-Type: image/jpeg\r\n"
    "Content-Length: %u\r\n\r\n";


// ========================================================
// LED PWM SETUP
// COMPATIBLE WITH ESP32 ARDUINO CORE 2.x AND 3.x
// ========================================================

void setupFlashLED() {

#if ESP_ARDUINO_VERSION_MAJOR >= 3

    ledcAttach(
        FLASH_LED_PIN,
        5000,
        8
    );

    ledcWrite(
        FLASH_LED_PIN,
        ledBrightness
    );

#else

    ledcSetup(
        7,
        5000,
        8
    );

    ledcAttachPin(
        FLASH_LED_PIN,
        7
    );

    ledcWrite(
        7,
        ledBrightness
    );

#endif

}


// ========================================================
// SET LED BRIGHTNESS
// VALUE: 0-255
// ========================================================

void setFlashBrightness(int brightness) {

    brightness = constrain(
        brightness,
        0,
        255
    );

    ledBrightness = brightness;

#if ESP_ARDUINO_VERSION_MAJOR >= 3

    ledcWrite(
        FLASH_LED_PIN,
        ledBrightness
    );

#else

    ledcWrite(
        7,
        ledBrightness
    );

#endif

    Serial.printf(
        "LED brightness: %d\n",
        ledBrightness
    );

}


// ========================================================
// CAMERA CONFIGURATION
// ========================================================

bool initializeCamera() {

    camera_config_t config;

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

    config.xclk_freq_hz = 20000000;

    config.pixel_format = PIXFORMAT_JPEG;

    config.frame_size = FRAMESIZE_VGA;

    config.jpeg_quality = 12;

    config.fb_count = 2;

    config.grab_mode = CAMERA_GRAB_LATEST;

    config.fb_location = CAMERA_FB_IN_PSRAM;


    // Initialize camera

    esp_err_t result = esp_camera_init(&config);

    if (result != ESP_OK) {
        Serial.printf(
            "Camera initialization failed: 0x%x\n",
            result
        );
        return false;
    }
      sensor_t *s = esp_camera_sensor_get();

    // s->set_hmirror(s, 0);  // Horizontal mirror OFF
    // s->set_vflip(s, 1);    // Vertical flip ON
    Serial.println("Camera initialized successfully.");
    return true;
}


static esp_err_t index_handler(
    httpd_req_t* request
) {

    const char webpage[] = R"rawliteral(

<!DOCTYPE html>

<html>

<head>

<meta name="viewport"
content="width=device-width, initial-scale=1">

<title>MARS Rover Camera</title>

<style>

body {
    margin: 0;
    background: #101820;
    color: white;
    font-family: Arial;
    text-align: center;
}

h2 {
    padding: 15px;
}

img {
    width: 100%;
    max-width: 800px;
}

input {
    width: 80%;
}

</style>

</head>

<body>

<h2>MARS Rover Live Camera</h2>

<img src="http://%IP%:81/stream">

<br><br>

<label>Flash LED Brightness</label>

<br>

<input type="range"
min="0"
max="255"
value="0"
id="brightness"
oninput="changeLED(this.value)">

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


    String page = webpage;

    page.replace(
        "%IP%",
        WiFi.localIP().toString()
    );

    httpd_resp_set_type(
        request,
        "text/html"
    );

    httpd_resp_send(
        request,
        page.c_str(),
        page.length()
    );

    return ESP_OK;

}


// ========================================================
// CAMERA STATUS
// ========================================================

static esp_err_t status_handler(
    httpd_req_t* request
) {

    char response[128];

    snprintf(
        response,
        sizeof(response),
        "{\"camera\":\"online\",\"ip\":\"%s\",\"led\":%d}",
        WiFi.localIP().toString().c_str(),
        ledBrightness
    );

    httpd_resp_set_type(
        request,
        "application/json"
    );

    httpd_resp_send(
        request,
        response,
        HTTPD_RESP_USE_STRLEN
    );

    return ESP_OK;

}


// ========================================================
// LED CONTROL
//
// Example:
// /control?var=led_intensity&val=150
// ========================================================

static esp_err_t control_handler(
    httpd_req_t* request
) {

    char query[100];

    char variable[32];

    char value[16];


    if (
        httpd_req_get_url_query_str(
            request,
            query,
            sizeof(query)
        ) != ESP_OK
    ) {

        httpd_resp_send_err(
            request,
            HTTPD_400_BAD_REQUEST,
            "Missing query"
        );

        return ESP_FAIL;

    }


    if (
        httpd_query_key_value(
            query,
            "var",
            variable,
            sizeof(variable)
        ) != ESP_OK
    ) {

        httpd_resp_send_err(
            request,
            HTTPD_400_BAD_REQUEST,
            "Missing variable"
        );

        return ESP_FAIL;

    }


    if (
        httpd_query_key_value(
            query,
            "val",
            value,
            sizeof(value)
        ) != ESP_OK
    ) {

        httpd_resp_send_err(
            request,
            HTTPD_400_BAD_REQUEST,
            "Missing value"
        );

        return ESP_FAIL;

    }


    // Flash LED brightness

    if (
        strcmp(
            variable,
            "led_intensity"
        ) == 0
    ) {

        int brightness = atoi(value);

        setFlashBrightness(brightness);

    }


    httpd_resp_set_type(
        request,
        "text/plain"
    );

    httpd_resp_send(
        request,
        "OK",
        HTTPD_RESP_USE_STRLEN
    );

    return ESP_OK;

}


// ========================================================
// MJPEG STREAM HANDLER
// PORT 81
// ========================================================

static esp_err_t stream_handler(
    httpd_req_t* request
) {

    camera_fb_t* frame = NULL;

    esp_err_t result = ESP_OK;

    size_t jpg_length = 0;

    uint8_t* jpg_buffer = NULL;


    httpd_resp_set_type(
        request,
        STREAM_CONTENT_TYPE
    );


    while (true) {

        frame = esp_camera_fb_get();

        if (!frame) {

            Serial.println(
                "Camera frame capture failed."
            );

            result = ESP_FAIL;

            break;

        }


        if (
            frame->format == PIXFORMAT_JPEG
        ) {

            jpg_buffer = frame->buf;

            jpg_length = frame->len;

        }


        char part_header[64];

        int header_length = snprintf(
            part_header,
            sizeof(part_header),
            STREAM_PART,
            jpg_length
        );


        result = httpd_resp_send_chunk(
            request,
            STREAM_BOUNDARY,
            strlen(STREAM_BOUNDARY)
        );


        if (result == ESP_OK) {

            result = httpd_resp_send_chunk(
                request,
                part_header,
                header_length
            );

        }


        if (result == ESP_OK) {

            result = httpd_resp_send_chunk(
                request,
                (const char*)jpg_buffer,
                jpg_length
            );

        }


        if (frame) {

            esp_camera_fb_return(frame);

            frame = NULL;

        }


        if (result != ESP_OK) {

            break;

        }


        result = httpd_resp_send_chunk(
            request,
            "\r\n",
            2
        );


        if (result != ESP_OK) {

            break;

        }

    }


    return result;

}


// ========================================================
// START CAMERA SERVER
// PORT 80
// ========================================================

void startCameraServer() {

    httpd_config_t config =
        HTTPD_DEFAULT_CONFIG();

    config.server_port = 80;

    config.ctrl_port = 32768;

    config.max_uri_handlers = 8;

    config.stack_size = 8192;


    if (
        httpd_start(
            &camera_httpd,
            &config
        ) == ESP_OK
    ) {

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


        httpd_register_uri_handler(
            camera_httpd,
            &index_uri
        );

        httpd_register_uri_handler(
            camera_httpd,
            &status_uri
        );

        httpd_register_uri_handler(
            camera_httpd,
            &control_uri
        );


        Serial.println(
            "Camera control server started on port 80."
        );

    }


    // ====================================================
    // STREAM SERVER PORT 81
    // ====================================================

    config.server_port = 81;

    config.ctrl_port = 32769;

    config.max_uri_handlers = 4;

    config.stack_size = 8192;


    if (
        httpd_start(
            &stream_httpd,
            &config
        ) == ESP_OK
    ) {


        httpd_uri_t stream_uri = {

            .uri = "/stream",

            .method = HTTP_GET,

            .handler = stream_handler,

            .user_ctx = NULL

        };


        httpd_register_uri_handler(
            stream_httpd,
            &stream_uri
        );


        Serial.println(
            "Stream server started on port 81."
        );

    }

}


// ========================================================
// WIFI CONNECTION
// ========================================================

void connectWiFi() {

    WiFi.mode(WIFI_STA);

    WiFi.setSleep(false);

    WiFi.begin(
        WIFI_SSID,
        WIFI_PASSWORD
    );


    Serial.print(
        "Connecting to Wi-Fi"
    );


    while (
        WiFi.status() != WL_CONNECTED
    ) {

        delay(500);

        Serial.print(".");

    }


    Serial.println();

    Serial.println(
        "Wi-Fi connected."
    );

    Serial.print(
        "ESP32-CAM IP: "
    );

    Serial.println(
        WiFi.localIP()
    );

}


// ========================================================
// SETUP
// ========================================================

void setup() {

    Serial.begin(115200);

    Serial.println();

    Serial.println(
        "================================"
    );

    Serial.println(
        "MARS ROVER ESP32-CAM"
    );

    Serial.println(
        "================================"
    );


    setupFlashLED();


    if (!initializeCamera()) {

        Serial.println(
            "Restarting due to camera failure."
        );

        delay(3000);

        ESP.restart();

    }


    connectWiFi();


    startCameraServer();


    Serial.println();

    Serial.println(
        "CAMERA READY"
    );

    Serial.print(
        "Webpage: http://"
    );

    Serial.println(
        WiFi.localIP()
    );

    Serial.print(
        "Stream: http://"
    );

    Serial.print(
        WiFi.localIP()
    );

    Serial.println(
        ":81/stream"
    );

}


// ========================================================
// LOOP
// ========================================================

void loop() {

    if (
        WiFi.status() != WL_CONNECTED
    ) {

        Serial.println(
            "Wi-Fi disconnected. Reconnecting..."
        );

        WiFi.disconnect();

        WiFi.reconnect();

        delay(5000);

    }

    delay(1000);

}
