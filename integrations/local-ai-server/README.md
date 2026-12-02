# Local AI inspection server

The Python standard-library server accepts JPEG images from the ESP32-CAM, calls a vision model, responds with the inspection result, and uploads the same image and inspection payload to the Laravel API. It uses no third-party Python packages.

## Requirements

- Python 3.10 or newer
- The laptop and camera connected to the same Wi-Fi network
- One vision provider:
  - Anthropic Claude API (initial configuration; requires an API key and internet access)
  - OpenAI API (requires an API key and internet access)
  - Ollama with an installed vision model (runs inference locally)
- A registered device and a Sanctum service token with `inspections:write`

## Configure

1. Copy `config.example.env` to `.env` in this folder.
2. Set `DEVICE_CODE` to the exact device code registered in the dashboard.
3. Set a long, random `DEVICE_SHARED_TOKEN`; use the same value in the Arduino sketch.
4. Configure the AI provider and its model/key. The default is `anthropic`.
5. Set `DASHBOARD_API_URL` to the Laravel URL reachable from the laptop:
   - This Dockerized server: use `http://host.docker.internal:8080/api/v1/inspections/results` for the Laravel Docker Compose port 8080, or `http://host.docker.internal:8000/api/v1/inspections/results` for `php artisan serve`.
   - Running the Python server directly (without Docker): use `http://127.0.0.1:8080/api/v1/inspections/results` or port 8000 as appropriate.
6. Set `DASHBOARD_API_TOKEN` to a Sanctum token created with:

   ```powershell
   php artisan service:token "Inference Service" --ability=inspections:write
   ```

   The command prints the token once. Keep it only in this local `.env`; do not commit it.

For Ollama, install Ollama separately, download a vision-capable model, set `AI_PROVIDER=ollama`, and set `OLLAMA_MODEL` to the installed model. The default model name in the example is `qwen2.5vl:7b`. The example URL uses `host.docker.internal` so this container can reach Ollama on the laptop; for a non-Docker run, change it to `http://127.0.0.1:11434`.

## Run

### Run with Docker (recommended)

From this directory, copy `config.example.env` to `.env`, edit the values above, then run:

```powershell
Copy-Item config.example.env .env
docker compose up --build -d
docker compose logs -f
```

Docker publishes the configured `PORT` (default `8001`) and stores the retry outbox in a named volume. The server listens on `0.0.0.0`, so devices on the local network can connect. Check laptop firewall rules if the camera cannot connect. The laptop's LAN IPv4 address (not `127.0.0.1`) goes in the Arduino sketch.

Health check:

```powershell
Invoke-RestMethod http://127.0.0.1:8001/health
```

For a non-Docker run, use Python 3.10+ and run `python server.py` from this directory after creating `.env`.

The local API is `POST /api/inspect`, accepts raw `image/jpeg`, and requires `X-Device-Token`. `X-Device-Code` is optional and defaults to `DEVICE_CODE`.

## Delivery and retries

Inspection results and images are persisted in the local SQLite outbox before dashboard delivery. Failed dashboard deliveries are retried with exponential backoff; Laravel's `409 DUPLICATE_INSPECTION` is treated as delivered because it means the same UUID was already accepted. The outbox database contains captured images and must be kept private. Do not delete it while unsent items remain.

If the analysis succeeds but Laravel is unavailable, the result is still returned to the ESP32-CAM and the response says `dashboard_synced: false`; the outbox will retry delivery. The LCD shows the defect/pass result, not the dashboard sync state.

## Troubleshooting AI errors

- `AI_QUOTA_EXCEEDED` means the cloud provider account has no remaining API credits. Add API credits with that provider, or install a vision-capable Ollama model and switch `AI_PROVIDER=ollama` and `OLLAMA_MODEL` in `.env`. Restart with `docker compose up -d --force-recreate`.
- `AI_PROVIDER_RATE_LIMITED` means the provider is throttling requests; wait and retry.
- `AI_PROVIDER_AUTH_FAILED` means the provider rejected the configured key or account access.
- `docker compose logs -f` includes the HTTP status and exact JSON response sent by the local server. Request headers, tokens, images, and raw provider response bodies are not logged.
- If using Ollama, the configured model must be downloaded and support image input. On the host, `ollama list` shows installed models; download a vision model before selecting it.

## Result mapping and limitations

- Empty detections map to `PASS`; one or more detections map to `DEFECT`.
- The server generates an inspection UUID and UTC timestamp for each capture.
- Confidence is the model's estimate, not a calibrated probability. The model may miss or invent defects; validate it against real fabric and do not use this prototype as an unsupervised production quality gate.
- The vision model is asked to omit bounding boxes unless it can provide reliable coordinates. Defect class and confidence are required by the dashboard API.
- With Anthropic or OpenAI, the image is sent to that provider. Use Ollama when the image must stay on the laptop.
- Provider API pricing, availability, model identifiers, and image-handling policies are set by the provider and may change. Check them before use.
- Local server access is protected by a shared device token, not TLS. Use only on a trusted LAN and do not expose port 8001 to the public internet.
