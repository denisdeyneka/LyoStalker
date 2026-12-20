#include <Arduino.h>
#include <NimBLEDevice.h>
#include <stdio.h>
#include <string>
#include <map>
#include <string.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/queue.h>

// LyoStalker BLE receiver plus one Varian PCG-750 pressure gauge.
const uint16_t TZONE_MANUFACTURER_ID = 0x2308;
const uint16_t SCAN_INTERVAL = 100;
const uint16_t SCAN_WINDOW = 100;
const int RS232_RX = 21;
const int RS232_TX = 5;
const uint32_t RS232_BAUD = 57600;
const uint32_t PRESSURE_POLL_INTERVAL_MS = 2000;
const uint32_t BLE_FORWARD_INTERVAL_MS = 2000;

const uint16_t PID_SERIAL = 207;
const uint16_t PID_PRODUCT = 208;
const uint16_t PID_MANUFACTURER = 209;
const uint16_t PID_MODEL = 210;
const uint16_t PID_VERSION = 218;
const uint16_t PID_PRESSURE = 221;

NimBLEScan* pBLEScan = nullptr;
uint32_t totalPackets = 0;
uint32_t tzonePackets = 0;
portMUX_TYPE counterMux = portMUX_INITIALIZER_UNLOCKED;
SemaphoreHandle_t serialOutputMutex = nullptr;
uint32_t lastPressureIdentityAttempt = 0;
uint32_t pressurePollCount = 0;
uint32_t pressureSerial = 0;
bool pressureSerialKnown = false;
TaskHandle_t pressureTaskHandle = nullptr;
QueueHandle_t bleQueue = nullptr;
uint32_t droppedBlePackets = 0;
uint8_t lastPidError = 0;
uint8_t lastPidResponseLength = 0;
uint8_t lastRequestPid = 0;
uint8_t lastRequestBytes = 0;
char lastRequestHex[23] = "";
char lastResponseHex[129] = "";

void emitJsonLine(const char* json) {
    if (serialOutputMutex != nullptr) xSemaphoreTake(serialOutputMutex, portMAX_DELAY);
    Serial.println(json);
    if (serialOutputMutex != nullptr) xSemaphoreGive(serialOutputMutex);
}

void sendStatus(const char* event) {
    uint32_t total;
    uint32_t tzone;
    uint32_t dropped;
    portENTER_CRITICAL(&counterMux);
    total = totalPackets;
    tzone = tzonePackets;
    dropped = droppedBlePackets;
    portEXIT_CRITICAL(&counterMux);
    char json[260];
    snprintf(json, sizeof(json),
        "{\"type\":\"status\",\"version\":1,\"event\":\"%s\",\"uptime_ms\":%lu,\"total_packets\":%lu,\"tzone_packets\":%lu,\"ble_queue_drops\":%lu}",
        event, (unsigned long)millis(), (unsigned long)total, (unsigned long)tzone, (unsigned long)dropped);
    emitJsonLine(json);
}

void sendPressureDiscoveryStatus(bool detected) {
    char json[320];
    snprintf(json, sizeof(json),
        "{\"type\":\"pressure_discovery\",\"detected\":%s,\"serial_number\":\"%lu\",\"error_code\":%u,\"response_bytes\":%u,\"request_pid\":%u,\"request_bytes\":%u,\"request_hex\":\"%s\",\"uptime_ms\":%lu}",
        detected ? "true" : "false", (unsigned long)pressureSerial,
        (unsigned)lastPidError, (unsigned)lastPidResponseLength,
        (unsigned)lastRequestPid, (unsigned)lastRequestBytes, lastRequestHex,
        (unsigned long)millis());
    emitJsonLine(json);
}

void readUsbCommands() {
    static char line[96];
    static size_t length = 0;
    while (Serial.available() > 0) {
        const char c = (char)Serial.read();
        if (c == '\r') continue;
        if (c == '\n') {
            line[length] = '\0';
            if (strstr(line, "identify_pressure") != nullptr) {
                if (pressureTaskHandle) xTaskNotifyGive(pressureTaskHandle);
            }
            length = 0;
        } else if (length + 1 < sizeof(line)) {
            line[length++] = c;
        } else {
            length = 0;
        }
    }
}

uint16_t calculateCRC(const uint8_t* data, size_t length) {
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < length; ++i) {
        crc ^= data[i];
        for (uint8_t bit = 0; bit < 8; ++bit)
            crc = (crc & 1) ? (crc >> 1) ^ 0x8408 : crc >> 1;
    }
    return crc;
}

void sendRequest(uint16_t pid) {
    uint8_t request[11] = {
        0x00, 0x00, 0x00, 0x05, 0x01,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00
    };
    request[5] = (pid >> 8) & 0xFF;
    request[6] = pid & 0xFF;
    uint16_t crc = calculateCRC(request, 9);
    request[9] = crc & 0xFF;
    request[10] = crc >> 8;
    lastRequestPid = (uint8_t)pid;
    for (size_t i = 0; i < sizeof(request); ++i) {
        snprintf(&lastRequestHex[i * 2], 3, "%02X", request[i]);
    }
    lastRequestBytes = (uint8_t)Serial2.write(request, sizeof(request));
    Serial2.flush();
}

void sendPidDiagnostic(uint16_t pid, const uint8_t* response, size_t length,
                       bool crcOk, bool valid) {
    size_t written = 0;
    for (size_t i = 0; i < length && i < 64; ++i) {
        snprintf(&lastResponseHex[written], sizeof(lastResponseHex) - written,
                 "%02X", response[i]);
        written += 2;
    }
    lastResponseHex[written] = '\0';

    char json[420];
    snprintf(json, sizeof(json),
        "{\"type\":\"pressure_transaction\",\"pid\":%u,\"tx_bytes\":%u,\"tx_hex\":\"%s\",\"rx_bytes\":%u,\"rx_hex\":\"%s\",\"crc_ok\":%s,\"valid\":%s,\"error_code\":%u,\"uptime_ms\":%lu}",
        (unsigned)pid, (unsigned)lastRequestBytes, lastRequestHex,
        (unsigned)length, lastResponseHex,
        crcOk ? "true" : "false", valid ? "true" : "false",
        (unsigned)lastPidError, (unsigned long)millis());
    emitJsonLine(json);
}

bool receiveResponse(uint8_t* response, size_t& length) {
    length = 0;
    const uint32_t started = millis();
    uint32_t lastByte = started;
    while (millis() - started < 1500) {
        while (Serial2.available()) {
            int byteValue = Serial2.read();
            if (length < 64) response[length++] = (uint8_t)byteValue;
            lastByte = millis();
        }
        if (length > 0 && millis() - lastByte >= 300) return true;
        delay(1);
    }
    return length > 0;
}

bool readPID(uint16_t pid, uint8_t* response, size_t& length, size_t& dataLength) {
    lastPidError = 0;
    lastPidResponseLength = 0;
    while (Serial2.available()) Serial2.read();
    sendRequest(pid);
    const bool received = receiveResponse(response, length);
    lastPidResponseLength = (uint8_t)length;
    bool crcOk = false;
    bool valid = false;
    if (!received) {
        lastPidError = 1;  // No bytes before timeout.
    } else if (length < 11) {
        lastPidError = 2;  // Incomplete response.
    } else {
        crcOk = calculateCRC(response, length) == 0;
        if (!crcOk) {
            lastPidError = 3;  // CRC mismatch.
        } else if (response[4] != 0x02) {
            lastPidError = 4;  // Unexpected response type.
        } else {
            const uint16_t responsePID = ((uint16_t)response[5] << 8) | response[6];
            if (responsePID != pid) {
                lastPidError = 5;  // Response belongs to another PID.
            } else if (response[3] < 5 || length != (size_t)(6 + response[3])) {
                lastPidError = 6;  // Invalid frame length.
            } else {
                dataLength = response[3] - 5;
                valid = true;
            }
        }
    }
    if (!valid) sendPidDiagnostic(pid, response, length, crcOk, valid);
    return valid;
}

bool readStringPID(uint16_t pid, char* output, size_t capacity) {
    uint8_t response[64];
    size_t length = 0, dataLength = 0;
    if (!readPID(pid, response, length, dataLength) || capacity == 0) return false;
    size_t written = 0;
    for (size_t i = 0; i < dataLength && written + 1 < capacity; ++i) {
        char c = (char)response[9 + i];
        if (c == '\0') break;
        if ((uint8_t)c >= 0x20) output[written++] = c;
    }
    output[written] = '\0';
    return written > 0;
}

bool readUint32PID(uint16_t pid, uint32_t& value) {
    uint8_t response[64];
    size_t length = 0, dataLength = 0;
    if (!readPID(pid, response, length, dataLength)) return false;
    if (dataLength != 4) {
        lastPidError = 7;
        return false;
    }
    value = ((uint32_t)response[9] << 24) | ((uint32_t)response[10] << 16) |
            ((uint32_t)response[11] << 8) | response[12];
    return true;
}

void escapeJsonString(const char* source, char* target, size_t capacity) {
    size_t written = 0;
    for (size_t i = 0; source[i] != '\0' && written + 1 < capacity; ++i) {
        const char c = source[i];
        if ((c == '"' || c == '\\') && written + 2 < capacity) target[written++] = '\\';
        if ((uint8_t)c >= 0x20) target[written++] = c;
    }
    target[written] = '\0';
}

void sendPressureIdentity() {
    char product[80] = "", manufacturer[80] = "", model[80] = "", version[80] = "";
    char safeProduct[160], safeManufacturer[160], safeModel[160], safeVersion[160];
    readStringPID(PID_PRODUCT, product, sizeof(product));
    readStringPID(PID_MANUFACTURER, manufacturer, sizeof(manufacturer));
    readStringPID(PID_MODEL, model, sizeof(model));
    readStringPID(PID_VERSION, version, sizeof(version));
    escapeJsonString(product, safeProduct, sizeof(safeProduct));
    escapeJsonString(manufacturer, safeManufacturer, sizeof(safeManufacturer));
    escapeJsonString(model, safeModel, sizeof(safeModel));
    escapeJsonString(version, safeVersion, sizeof(safeVersion));
    // Four escaped identity strings can require up to 159 bytes each.
    char json[800];
    snprintf(json, sizeof(json),
        "{\"type\":\"pressure_identification\",\"serial_number\":\"%lu\",\"product\":\"%s\",\"manufacturer\":\"%s\",\"model\":\"%s\",\"software_version\":\"%s\",\"uptime_ms\":%lu}",
        (unsigned long)pressureSerial, safeProduct, safeManufacturer, safeModel, safeVersion, (unsigned long)millis());
    emitJsonLine(json);
    pressureSerialKnown = true;
}

bool identifyPressureGauge() {
    uint32_t serialValue = 0;
    if (!readUint32PID(PID_SERIAL, serialValue)) {
        sendPressureDiscoveryStatus(false);
        return false;
    }
    pressureSerial = serialValue;
    sendPressureDiscoveryStatus(true);
    sendPressureIdentity();
    return true;
}

void readPressure() {
    uint8_t response[64];
    size_t length = 0, dataLength = 0;
    const bool ok = readPID(PID_PRESSURE, response, length, dataLength) && dataLength == 4;
    double pressure = 0;
    if (ok) {
        const uint32_t raw = ((uint32_t)response[9] << 24) | ((uint32_t)response[10] << 16) |
                             ((uint32_t)response[11] << 8) | response[12];
        pressure = (int32_t)raw / 1048576.0;
    } else if (lastPidError == 0) {
        lastPidError = 7;
    }

    char json[320];
    char sensorId[16];
    if (pressureSerialKnown) {
        snprintf(sensorId, sizeof(sensorId), "%lu", (unsigned long)pressureSerial);
    } else {
        strcpy(sensorId, "unknown");
    }
    if (ok) {
        snprintf(json, sizeof(json),
            "{\"type\":\"pressure_reading\",\"serial_number\":\"%s\",\"pressure_mbar\":%.6f,\"reading_ok\":true,\"poll\":%lu,\"uptime_ms\":%lu}",
            sensorId,
            pressure, (unsigned long)++pressurePollCount, (unsigned long)millis());
    } else {
        snprintf(json, sizeof(json),
            "{\"type\":\"pressure_reading\",\"serial_number\":\"%s\",\"pressure_mbar\":null,\"reading_ok\":false,\"poll\":%lu,\"uptime_ms\":%lu}",
            sensorId,
            (unsigned long)++pressurePollCount, (unsigned long)millis());
    }
    emitJsonLine(json);
}

void pressureTask(void*) {
    TickType_t nextPoll = xTaskGetTickCount();
    bool needIdentity = true;
    for (;;) {
        if (ulTaskNotifyTake(pdTRUE, 0)) needIdentity = true;
        readPressure();
        const uint32_t now = millis();
        if (needIdentity) {
            lastPressureIdentityAttempt = now;
            identifyPressureGauge();
            needIdentity = false;
        }
        // Skip missed deadlines after slow identification or timeouts.
        if (xTaskGetTickCount() - nextPoll >= pdMS_TO_TICKS(PRESSURE_POLL_INTERVAL_MS))
            nextPoll = xTaskGetTickCount();
        vTaskDelayUntil(&nextPoll, pdMS_TO_TICKS(PRESSURE_POLL_INTERVAL_MS));
    }
}

struct BlePacket {
    char mac[18];
    uint32_t receivedAt;
    int rssi;
    uint8_t length;
    uint8_t data[31];
};

class ScanCallbacks : public NimBLEScanCallbacks {
    void onResult(const NimBLEAdvertisedDevice* device) override {
        portENTER_CRITICAL(&counterMux);
        totalPackets++;
        portEXIT_CRITICAL(&counterMux);
        if (!device->haveManufacturerData()) return;
        std::string data = device->getManufacturerData();
        if (data.length() < 2 || (uint8_t)data[0] != 0x23 || (uint8_t)data[1] != 0x08) return;
        portENTER_CRITICAL(&counterMux);
        tzonePackets++;
        portEXIT_CRITICAL(&counterMux);
        BlePacket packet{};
        if (data.size() > sizeof(packet.data)) return;
        const std::string mac = device->getAddress().toString();
        snprintf(packet.mac, sizeof(packet.mac), "%s", mac.c_str());
        packet.receivedAt = millis();
        packet.rssi = device->getRSSI();
        packet.length = data.size();
        memcpy(packet.data, data.data(), packet.length);
        if (!bleQueue || xQueueSend(bleQueue, &packet, 0) != pdTRUE) {
            portENTER_CRITICAL(&counterMux);
            droppedBlePackets++;
            portEXIT_CRITICAL(&counterMux);
        }
    }
};

ScanCallbacks scanCallbacks;

void setup() {
    Serial.begin(115200);
    serialOutputMutex = xSemaphoreCreateMutex();
    bleQueue = xQueueCreate(128, sizeof(BlePacket));
    Serial2.begin(RS232_BAUD, SERIAL_8N1, RS232_RX, RS232_TX);
    delay(1000);
    NimBLEDevice::init("LyoStalker");
    pBLEScan = NimBLEDevice::getScan();
    pBLEScan->setScanCallbacks(&scanCallbacks, true);
    pBLEScan->setActiveScan(true);
    pBLEScan->setInterval(SCAN_INTERVAL);
    pBLEScan->setWindow(SCAN_WINDOW);
    sendStatus("started");
    pBLEScan->start(0, false);
    xTaskCreate(pressureTask, "pcg750", 8192, nullptr, 2, &pressureTaskHandle);
}

void loop() {
    static uint32_t lastStatus = 0;
    static uint32_t lastForward = 0;
    static std::map<std::string, BlePacket> latest;
    readUsbCommands();
    BlePacket packet;
    // Bound work per iteration so a busy radio cannot starve USB output.
    for (int i = 0; bleQueue && i < 64 && xQueueReceive(bleQueue, &packet, 0) == pdTRUE; ++i)
        latest[packet.mac] = packet;
    uint32_t now = millis();
    if (now - lastForward >= BLE_FORWARD_INTERVAL_MS) {
        lastForward = now;
        for (const auto& entry : latest) {
            const BlePacket& item = entry.second;
            char hexData[63];
            for (size_t i = 0; i < item.length; ++i)
                snprintf(&hexData[i * 2], 3, "%02X", item.data[i]);
            hexData[item.length * 2] = '\0';
            char json[220];
            snprintf(json, sizeof(json),
                "{\"type\":\"advertisement\",\"version\":1,\"mac\":\"%s\",\"rssi\":%d,\"uptime_ms\":%lu,\"manufacturer_data\":\"%s\"}",
                item.mac, item.rssi, (unsigned long)item.receivedAt, hexData);
            emitJsonLine(json);
        }
        latest.clear();
    }
    if (now - lastStatus >= 10000) {
        lastStatus = now;
        sendStatus("running");
    }
    delay(5);
}
