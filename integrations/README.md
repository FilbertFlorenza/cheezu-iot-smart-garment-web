# Integrations

Two independent programs connect the ESP32-CAM to the Laravel dashboard:

- [`local-ai-server/`](local-ai-server/README.md) receives a JPEG, analyses it, returns a short result to the camera, and syncs the inspection to Laravel.
- [`esp32-cam-client/`](esp32-cam-client/README.md) captures a JPEG when its button is pressed and displays the server response on a 16x2 I2C LCD.

The laptop and ESP32-CAM must be on the same Wi-Fi network. Register the camera's `DEVICE_CODE` in the dashboard and issue a Sanctum service token with the `inspections:write` ability before testing end-to-end.

The initial server configuration uses Anthropic Claude, as selected. Ollama and OpenAI are also supported by changing `AI_PROVIDER`. Images are sent to the configured AI provider; select Ollama if images must remain on the laptop.

These are separate integration programs. They do not add routes or change the Laravel application.
