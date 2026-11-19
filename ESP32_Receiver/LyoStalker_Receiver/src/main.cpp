
#include <Arduino.h>
#include <NimBLEDevice.h>
#include <stdio.h>

// ==========================================
// LyoStalker — ESP32 BLE Receiver
// Версия 0.5
// Передача BLE-рекламы TZONE в JSON
// ==========================================

const uint16_t TZONE_MANUFACTURER_ID = 0x2308;

// Настройки BLE — оставляем проверенные в v0.4
const uint16_t SCAN_INTERVAL = 100;
const uint16_t SCAN_WINDOW = 100;

// Объект BLE-сканера
NimBLEScan* pBLEScan = nullptr;

// Счётчики принятых пакетов
uint32_t totalPackets = 0;
uint32_t tzonePackets = 0;

// Защита счётчиков при обращении из разных задач
portMUX_TYPE counterMux = portMUX_INITIALIZER_UNLOCKED;


// ==========================================
// Отправка служебного JSON-сообщения
// ==========================================

void sendStatus(const char* event) {

    uint32_t total;
    uint32_t tzone;

    portENTER_CRITICAL(&counterMux);
    total = totalPackets;
    tzone = tzonePackets;
    portEXIT_CRITICAL(&counterMux);

    Serial.printf(
        "{\"type\":\"status\","
        "\"version\":1,"
        "\"event\":\"%s\","
        "\"uptime_ms\":%lu,"
        "\"total_packets\":%lu,"
        "\"tzone_packets\":%lu}\n",
        event,
        (unsigned long)millis(),
        (unsigned long)total,
        (unsigned long)tzone
    );
}


// ==========================================
// Обработчик BLE-рекламы
// ==========================================

class ScanCallbacks : public NimBLEScanCallbacks {

    void onResult(const NimBLEAdvertisedDevice* device) override {

        // Счётчик всех принятых BLE-пакетов
        portENTER_CRITICAL(&counterMux);
        totalPackets++;
        portEXIT_CRITICAL(&counterMux);

        // Проверяем наличие Manufacturer Data
        if (!device->haveManufacturerData()) {
            return;
        }

        std::string data = device->getManufacturerData();

        if (data.length() < 2) {
            return;
        }

        // Проверяем первые два байта Manufacturer ID
        // TZONE: 23 08

        if ((uint8_t)data[0] != 0x23 ||
            (uint8_t)data[1] != 0x08) {
            return;
        }

        portENTER_CRITICAL(&counterMux);
        tzonePackets++;
        portEXIT_CRITICAL(&counterMux);

        // ==================================
        // Преобразование Manufacturer Data
        // в HEX-строку
        // ==================================

        char hexData[511];

        size_t dataLength = data.length();

        if (dataLength > 255) {
            dataLength = 255;
        }

        for (size_t i = 0; i < dataLength; i++) {

            snprintf(
                &hexData[i * 2],
                3,
                "%02X",
                (uint8_t)data[i]
            );
        }

        hexData[dataLength * 2] = '\0';

        // ==================================
        // Формирование JSON
        // ==================================

        std::string mac = device->getAddress().toString();

        char json[700];

        snprintf(
            json,
            sizeof(json),
            "{\"type\":\"advertisement\","
            "\"version\":1,"
            "\"mac\":\"%s\","
            "\"rssi\":%d,"
            "\"uptime_ms\":%lu,"
            "\"manufacturer_data\":\"%s\"}",
            mac.c_str(),
            device->getRSSI(),
            (unsigned long)millis(),
            hexData
        );

        // Одна строка JSON — один принятый пакет
        Serial.println(json);
    }
};


// Создаём обработчик
ScanCallbacks scanCallbacks;


// ==========================================
// Инициализация ESP32
// ==========================================

void setup() {

    Serial.begin(115200);
    delay(1000);

    // Инициализация BLE
    NimBLEDevice::init("LyoStalker");

    // Получаем BLE-сканер
    pBLEScan = NimBLEDevice::getScan();

    // Разрешаем повторную передачу пакетов
    pBLEScan->setScanCallbacks(&scanCallbacks, true);

    // Активное сканирование — как в проверенной v0.4
    pBLEScan->setActiveScan(true);

    // Параметры сканирования
    pBLEScan->setInterval(SCAN_INTERVAL);
    pBLEScan->setWindow(SCAN_WINDOW);

    // Служебное сообщение о запуске
    sendStatus("started");

    // Непрерывное сканирование
    pBLEScan->start(0, false);
}


// ==========================================
// Основной цикл
// ==========================================

void loop() {

    static uint32_t lastStatus = 0;

    // Служебный отчёт каждые 10 секунд
    if (millis() - lastStatus >= 10000) {

        lastStatus = millis();

        sendStatus("running");
    }

    delay(100);
}
