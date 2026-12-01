# ESP32-CAM + LCD client

Arduino sketch for the AI Thinker ESP32-CAM. Pressing the button captures a JPEG, posts it to the laptop's local server, and shows the returned PASS/DEFECT summary on a 16x2 I2C LCD.

## Wiring

| Component | ESP32-CAM |
|---|---|
| I2C LCD SDA | GPIO 15 |
| I2C LCD SCL | GPIO 14 |
| I2C LCD VCC | 5V (check the LCD backpack/module requirements) |
| I2C LCD GND | GND |
| Capture button side 1 | GPIO 13 |
| Capture button side 2 | GND |

This wiring uses the AI Thinker camera pin map and `INPUT_PULLUP` for the button. GPIO 14/15 are also connected to the board's microSD interface: **do not use microSD while the LCD is connected**. Confirm the LCD module's I2C voltage compatibility; use a level shifter if its pull-ups would expose ESP32 pins to 5V.

The sketch assumes an I2C backpack at address `0x27`. If yours uses `0x3F`, change the address in the sketch. Power the ESP32-CAM from a stable supply capable of its camera/Wi-Fi peak current.

## Arduino IDE

1. Install Espressif's `esp32` Arduino board package.
2. Select **AI Thinker ESP32-CAM**.
3. Install `LiquidCrystal_I2C` and `ArduinoJson` through Arduino Library Manager.
4. Enter Wi-Fi credentials, laptop LAN IP, device code, and the same shared token as the local server in `ESP32_CAM_LCD.ino`.
5. Upload using the board's normal ESP32-CAM programming procedure.

Use the laptop's LAN IPv4 address for `SERVER_URL`; do not use `localhost` or `127.0.0.1` from the ESP32. Example: `http://192.168.1.10:8001/api/inspect`.

The server's AI request can take a while, so the HTTP timeout is 180 seconds. Firmware compilation and physical camera/LCD behavior need verification with the exact ESP32 board, LCD backpack, Arduino core, and wiring.
