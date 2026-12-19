# SPACE POD

SPACE POD is an educational spacecraft-resource simulator and mission-control server for Raspberry Pi. It provides:

- Local AI analysis through ORION and a Qwen 2.5 GGUF model
- Water, oxygen, temperature, and resource-loss history in SQLite
- ESP32-CAM status, MJPEG stream, and LED control
- Arduino rover connection and movement commands
- REST endpoints suitable for a mobile or web mission-control interface

The Flask server listens on port `5000`. ORION's local OpenAI-compatible server listens on port `8080`.

## Features

### Resource simulation

- Analyze current water, oxygen, and temperature readings
- Store daily resource snapshots
- Retrieve complete or recent resource history
- Generate concise voice-style reports from stored snapshots

### Camera

- Check ESP32-CAM availability
- Proxy the camera's MJPEG stream
- Display a full-width camera view
- Adjust camera LED brightness

### Rover

- Connect to an Arduino over USB serial
- Send forward, backward, left, right, and stop commands
- Report connection and current-command status

## Project structure

```text
app.py                 Flask server, AI startup, simulation and history routes
history_db.py          SQLite database helpers
cam.py                 ESP32-CAM routes
rover.py               Arduino serial rover control
voice.py               Voice/ORION report route
requirements.txt       Python dependencies
spacepod_history.db    SQLite resource history
models/                Local GGUF model files
```

## Hardware requirements

- Raspberry Pi or compatible Linux computer
- ESP32-CAM compatible with ESP32-CAM-style `/stream`, `/control`, and `/` endpoints
- Arduino connected as `/dev/ttyACM0`
- USB serial access for the Arduino
- Approximately 1 GB free for the included Qwen model

## Default hardware configuration

Update these values in the source files for your hardware:

| Setting | Default | File |
|---|---|---|
| Flask host/port | `0.0.0.0:5000` | `app.py` |
| ORION host/port | `127.0.0.1:8080` | `app.py`, `voice.py` |
| GGUF model | `models/qwen2.5-1.5b-instruct-q4_k_m.gguf` | `app.py` |
| ESP32-CAM IP | `192.168.157.221` | `cam.py` |
| Arduino serial port | `/dev/ttyACM0` | `rover.py` |
| Arduino baud rate | `115200` | `rover.py` |

## Installation

The following steps install and run the project on a Raspberry Pi or compatible Linux computer.

### 1. Install system packages

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git cmake build-essential
```

### 2. Clone the project

```bash
cd ~
git clone https://github.com/IshaanShivalli/MARS-roverPI.git
cd MARS-roverPI
```

### 3. Create a Python environment

Use Python 3.10 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install flask requests pyserial
```

### 4. Install llama.cpp

Build llama.cpp so `llama-server` is available:

```bash
cd ~
git clone https://github.com/ggerganov/llama.cpp.git
cd llama.cpp
cmake -B build
cmake --build build --config Release -j
sudo ln -sf "$PWD/build/bin/llama-server" /usr/local/bin/llama-server
llama-server --version
```

The application also searches for `llama-server` in `/usr/bin` and these directories:

```text
~/llama.cpp/build/bin/llama-server
~/Desktop/llama.cpp/build/bin/llama-server
```

### 5. Add the local AI model

Create the `models` directory and place the GGUF model in it:

```bash
cd ~/MARS-roverPI
mkdir -p models
cp /path/to/qwen2.5-1.5b-instruct-q4_k_m.gguf models/
```

The model must exist at:

```text
models/qwen2.5-1.5b-instruct-q4_k_m.gguf
```

### 6. Configure the hardware

Before starting the server, update the defaults to match your devices:

- Set the ESP32-CAM IP in `cam.py`.
- Set the Arduino serial port and baud rate in `rover.py`.
- Set the `llama-server` model path or port if you changed the defaults in `app.py`.
- Ensure the Arduino is connected over USB and accessible as the configured serial port.

## Run

Start the server:

```bash
cd ~/MARS-roverPI
source .venv/bin/activate
python3 app.py
```

The startup process:

1. Initializes `spacepod_history.db`
2. Registers camera, rover, and voice routes
3. Starts `llama-server` on port `8080`
4. Waits up to five minutes for ORION to become ready
5. Starts the Flask API on port `5000`

Press `Ctrl+C` to stop Flask. The server will also terminate the model process it started.

## API

### Server information

```http
GET /
```

### Health

```http
GET /health
```

### AI resource analysis

```http
POST /analyse
Content-Type: application/json

{
  "water": 72,
  "oxygen": 88,
  "temperature": 21
}
```

`POST /` with the same JSON body is accepted as a compatibility alias for `/analyse`.

### Save a resource snapshot

```http
POST /snapshot
Content-Type: application/json

{
  "day": 1,
  "water": 72,
  "oxygen": 88,
  "temperature": 21,
  "water_loss": 1.2,
  "oxygen_loss": 0.8,
  "daily_loss": 2.0
}
```

Water and oxygen must be between `0` and `100`; the day cannot be negative.

### Resource history

```http
GET /history
```

### Voice-style database report

```http
POST /voice-report
Content-Type: application/json

{
  "question": "How are our water and oxygen levels changing?"
}
```

The route reads the latest snapshot and up to five most recent snapshots, sends the database context to ORION, and returns a concise report.

### Camera

```http
GET /camera/status
GET /camera/stream
GET /camera/view
GET /camera/led?brightness=128
```

Brightness must be an integer from `0` through `255`.

### Rover

```http
GET /rover/status
GET /rover/connect
GET /rover/cmd/F
GET /rover/cmd/B
GET /rover/cmd/L
GET /rover/cmd/R
GET /rover/cmd/S
```

## Database

The SQLite database is created automatically at `spacepod_history.db`. The `resource_history` table contains:

| Column | Type | Description |
|---|---|---|
| `id` | INTEGER | Auto-incrementing record ID |
| `day` | INTEGER | Simulation day |
| `water` | REAL | Water level in percent |
| `oxygen` | REAL | Oxygen level in percent |
| `temperature` | REAL | Temperature in degrees Celsius |
| `water_loss` | REAL | Water loss for the snapshot |
| `oxygen_loss` | REAL | Oxygen loss for the snapshot |
| `daily_loss` | REAL | Combined daily loss |
| `recorded_at` | TEXT | Timestamp |

## Troubleshooting

- **ORION does not start:** Confirm `llama-server` is installed and executable, and that the model path exists.
- **Rover reports disconnected:** Check `/dev/ttyACM0`, Arduino permissions, baud rate, and that no other process has the serial port open.
- **Camera is offline:** Update `CAMERA_IP` in `cam.py` and verify that the ESP32-CAM stream and control endpoints are reachable.
- **Port 8080 is already in use:** `app.py` reuses an existing ORION health server at `127.0.0.1:8080` when it responds successfully.

## Safety notice

SPACE POD is an educational simulation. The readings and AI recommendations are not validated for real spacecraft, life-support, or safety-critical operations.
