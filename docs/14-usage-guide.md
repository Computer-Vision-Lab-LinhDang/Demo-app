# Hướng Dẫn Sử Dụng

Tài liệu này gom các lệnh vận hành chính cho MVP fingerprint edge platform:
dashboard online, PyQt5 offline UI, sensor IBScan, mock register, FLARE match,
completion audit, và gate capture thật.

## 1. Đường Dẫn Chính

Local workspace:

```bash
cd /home/linhdang/workspace2/fingerprint-edge-platform
```

Jetson:

```bash
ssh binhan1@100.119.114.90
cd ~/fingerprint-edge-platform
```

Runtime Python chính trên Jetson:

```text
edge CLI: /usr/bin/python3.8
offline UI: python3
FLARE: ~/fingerprint-edge-flare-venv/bin/python
```

Các thư mục quan trọng trên Jetson:

```text
FLARE root: ~/infer_FLARE
model artifacts: ~/fingerprint-edge-artifacts/flare-onnx-v0
mock fixtures: ~/fingerprint-edge-fixtures
sensor captures: ~/fingerprint-edge-sensor-captures
IBScan driver root: ~/SDK-Fingerprint-sensor/jetson-nano-fingerpint
```

## 2. Online Dashboard Trên Server

Online mode đúng nghĩa chạy ở server/control plane. Jetson không host dashboard
online; Jetson chỉ chạy edge runtime, sensor stack, recognition runtime và gửi
heartbeat/status về server.

Trên server/workstation:

```bash
cd /home/linhdang/workspace2/fingerprint-edge-platform

# Pull trạng thái hiện tại từ Jetson qua Tailscale/SSH vào dashboard fixture.
JETSON_HOST=binhan1@100.119.114.90 \
  ./scripts/server_pull_jetson_status.sh

# Host dashboard ở server.
HOST=0.0.0.0 PORT=5173 ./scripts/run_server_dashboard.sh
```

Mở trên chính server:

```text
http://127.0.0.1:5173/index.html
```

Nếu mở từ máy khác, dùng IP của server, không dùng IP Jetson. Dashboard hiện là
static read-only MVP; nó tự load `apps/dashboard/fixtures/edge-status.live.json`
nếu server đã pull heartbeat từ Jetson, nếu không thì fallback sang sample.

Chạy dashboard trực tiếp trên Jetson chỉ là local preview/smoke test asset, không
phải online mode production.

## 3. Offline PyQt5 UI

Trên Jetson, cắm màn hình/keyboard/mouse rồi chạy:

```bash
cd ~/fingerprint-edge-platform
./scripts/run_offline_ui.sh
```

UI offline dùng service layer `EdgeCliClient`, gọi các CLI:

```text
status -> fingerprint_edge.cli edge-status
sensor -> fingerprint_edge.cli sensor-probe / sensor-capture
verify/identify -> fingerprint_edge.cli match -> FLARE
```

Luồng đăng ký trong offline UI:

```text
Enroll tab
  -> nhập Person ID
  -> Start Preview để xem live fingerprint stream
  -> chọn finger trong danh sách cố định 1..10
  -> Capture Sample 1 và Sample 2
  -> sensor-capture lưu ảnh raw
  -> edge_store.sqlite3 lưu enrollment theo Person ID + finger ID
  -> backend/model runtime mới dùng raw sample này để extract embedding/index
```

Luồng xem dữ liệu đã đăng ký:

```text
Database tab
  -> Refresh
  -> click Person ID
  -> xem các ảnh fingerprint đã lưu cho ID đó
```

Luồng verify đúng:

```text
Verify tab
  -> nhập Claimed ID và chọn finger
  -> Start Preview
  -> đặt finger lên sensor
  -> Capture & Verify
  -> capture probe tạm, không ghi vào enrollment DB
  -> match 1:1, filter theo Claimed ID + finger
  -> hiển thị ảnh probe vừa capture và ảnh registered fingerprint được so khớp
```

Luồng identification đúng:

```text
Identify tab
  -> Start Preview
  -> đặt finger lên sensor
  -> Capture & Identify
  -> capture probe tạm, không ghi vào enrollment DB
  -> match 1:N toàn bộ enrollment DB
  -> hiển thị ảnh probe, ảnh best-match, top-1 ID/finger và top-k candidates
```

## 4. Health Check Nhanh

Không chạy FLARE để tiết kiệm thời gian:

```bash
cd ~/fingerprint-edge-platform
RUN_FLARE_MATCH=0 RUN_TRT_BENCHMARK=0 SENSOR_PREVIEW_DURATION=2 \
  ./scripts/jetson_full_acceptance.sh
```

Kỳ vọng:

```text
dashboard_http_ok=true
offline_ui_import_ok=true
edge-status health.status=healthy
sensor-probe ready_for_capture=true
sensor-preview-monitor preview_monitor_ok=true
sensor-capture device_opened=true
artifact-validate ok=true
mock registration OK
```

Nếu không đặt finger trên sensor, `sensor-capture` có thể trả timeout. Điều đó
được chấp nhận trong smoke test nếu device đã mở được và preview stream chạy.

## 5. Full Acceptance Với FLARE

```bash
cd ~/fingerprint-edge-platform
RUN_FLARE_MATCH=1 RUN_TRT_BENCHMARK=0 \
  ./scripts/jetson_full_acceptance.sh
```

Kỳ vọng cho mock pair:

```text
mock registration subject_id=00002313 finger_id=10
FLARE top-1 subject_id=00002313 finger_id=10
score ~= 0.700
```

Mock fixture đang dùng:

```text
gallery: ~/fingerprint-edge-fixtures/00002313_P_500_plain_10.png
probe:   ~/fingerprint-edge-fixtures/00002313_L_500_plain_10.png
```

## 6. Completion Audit JSON

Audit đầy đủ, có FLARE:

```bash
cd ~/fingerprint-edge-platform
AUDIT_RUN_FLARE_MATCH=1 AUDIT_RUN_SENSOR_MATCH=1 \
  AUDIT_SENSOR_MATCH_TIMEOUT_SECONDS=240 AUDIT_SENSOR_PREVIEW_DURATION=1 \
  AUDIT_SENSOR_WAIT_FOR_FINGER_TIMEOUT=1 AUDIT_SENSOR_CAPTURE_DURATION=1 \
  ./scripts/jetson_completion_audit.py > /tmp/fingerprint-completion-audit-flare.json
```

Đọc summary:

```bash
python3 - <<'PY'
import json
data = json.load(open("/tmp/fingerprint-completion-audit-flare.json"))
print(data["summary"])
for item in data["requirements"]:
    print(item["name"], item["status"])
PY
```

Trạng thái kỳ vọng sau khi đã có enrollment sensor thật:

```text
completion_ready=true
final_gate_passed=true
failed=[]
missing_or_unverified=[]
real_sensor_capture_registered=complete
real_sensor_enrollment_flare_match=complete
```

Nếu không bật `AUDIT_RUN_SENSOR_MATCH=1`, audit sẽ bỏ qua match thật để tiết
kiệm thời gian và `completion_ready` sẽ không đại diện cho full gate.

## 7. Sensor IBScan

Probe sensor:

```bash
cd ~/fingerprint-edge-platform
/usr/bin/python3.8 -m fingerprint_edge.cli sensor-probe
```

Kỳ vọng:

```text
ready_for_capture=true
blockers=[]
device=IBScan FIVE-0
libIBScanUltimate.so loadable=true
libIBScanNFIQ2.so loadable=true
```

Monitor preview, không enroll:

```bash
cd ~/fingerprint-edge-platform
DURATION=3 SAMPLE_INTERVAL=1 \
  OUTPUT_IMAGE=~/fingerprint-edge-sensor-captures/debug-preview/monitor-smoke.pgm \
  ./scripts/jetson_sensor_preview_monitor.sh
```

Kỳ vọng khi chưa đặt finger:

```text
sensor-preview-monitor ok=true
latest_preview=1600x1000, 1600000 bytes
mean=255.0
stddev=0.0
finger_seen=false
```

`mean=255.0` và `stddev=0.0` nghĩa là platen đang trắng, chưa có vân tay hợp lệ.

## 8. Capture Live Từ IBScan

Chạy capture/enroll từ sensor:

```bash
cd ~/fingerprint-edge-platform
ATTEMPTS=3 CAPTURE_DURATION=4 WAIT_FOR_FINGER_TIMEOUT=20 \
  SUBJECT_ID=sensor-live-test FINGER_ID=10 \
  ./scripts/jetson_live_sensor_capture.sh
```

Khi script in:

```text
place finger on the IBScan scanner now
```

đặt và giữ finger trên scanner cho tới khi capture xong.

Thành công cần có:

```text
capture_ok=true
saved_image=<path>
enrollment_id=<id>
```

Nếu thấy:

```text
error="Finger wait timeout"
latest_preview.mean=255.0
latest_preview.stddev=0.0
```

thì sensor vẫn mở được, nhưng chưa thấy finger hợp lệ.

## 9. Sensor -> Register -> FLARE Match

Đây là lệnh chốt gate vật lý end-to-end:

```bash
cd ~/fingerprint-edge-platform
ATTEMPTS=3 CAPTURE_DURATION=4 WAIT_FOR_FINGER_TIMEOUT=20 \
  FLARE_TIMEOUT_SECONDS=240 FLARE_NUM_WORKERS=0 FLARE_BATCH_SIZE=1 \
  SUBJECT_ID=sensor-live-flare FINGER_ID=10 \
  ./scripts/jetson_live_sensor_flare_match.sh
```

Luồng của script:

```text
sensor-probe
sensor-capture enroll
save PGM grayscale image
register raw sample vào edge store
list enrollments
stage PGM as BMP inside FLARE workdir
FLARE match dùng captured image làm probe
```

Thành công cần có:

```text
capture_ok=true
saved_image=<path>
enrollment_id=<id>
FLARE top-1 ...
```

Nếu không capture được finger thật, script sẽ dừng trước FLARE và in lý do.

Nếu đã capture/register thành công nhưng muốn chạy lại FLARE mà không capture
lại sensor:

```bash
cd ~/fingerprint-edge-platform
SUBJECT_ID=sensor-live-flare FINGER_ID=10 FLARE_TIMEOUT_SECONDS=240 \
  FLARE_NUM_WORKERS=0 FLARE_BATCH_SIZE=1 \
  ./scripts/jetson_match_latest_sensor_enrollment.sh
```

## 10. CLI Cơ Bản

Khởi tạo state:

```bash
/usr/bin/python3.8 -m fingerprint_edge.cli init \
  --state-dir ~/fingerprint-edge-state
```

Register một raw image:

```bash
/usr/bin/python3.8 -m fingerprint_edge.cli register \
  --state-dir ~/fingerprint-edge-state \
  --image ~/fingerprint-edge-fixtures/00002313_P_500_plain_10.png \
  --subject-id 00002313 \
  --finger-id 10 \
  --capture-mode manual_file
```

List enrollments:

```bash
/usr/bin/python3.8 -m fingerprint_edge.cli list-enrollments \
  --state-dir ~/fingerprint-edge-state
```

Run FLARE match:

```bash
~/fingerprint-edge-flare-venv/bin/python -m fingerprint_edge.cli match \
  --state-dir ~/fingerprint-edge-state \
  --probe-image ~/fingerprint-edge-fixtures/00002313_L_500_plain_10.png \
  --flare-root ~/infer_FLARE \
  --work-dir ~/fingerprint-flare-work-manual \
  --gpu 0 \
  --top-k 5 \
  --flare-num-workers 0 \
  --flare-batch-size 32 \
  --keep-work
```

## 11. Cách Đọc Lỗi Thường Gặp

Khi Jetson bị chậm hoặc không phản hồi sau một job FLARE nặng, chạy trực tiếp
trên Jetson:

```bash
cd ~/fingerprint-edge-platform
./scripts/jetson_recover_runtime.sh
```

Script này dừng các job FLARE/match cũ, probe sensor, và in `edge-status`.
Mặc định nó không bật dashboard trên Jetson vì online dashboard chạy ở server.
Nếu cần local preview asset trên Jetson, chạy:

```bash
START_LOCAL_DASHBOARD=1 ./scripts/jetson_recover_runtime.sh
```

`Finger wait timeout`:

```text
Sensor mở được nhưng không thấy finger hợp lệ trong wait window.
Đặt lại finger, tăng WAIT_FOR_FINGER_TIMEOUT nếu cần.
```

`preview mean=255.0 stddev=0.0`:

```text
Preview frame trắng hoàn toàn. Thường là chưa đặt finger hoặc finger chưa chạm đúng platen.
```

`ready_for_capture=false`:

```text
Kiểm tra USB, udev rule, /opt/IBScanUltimate/lib, và driver root.
```

`FLARE match chậm`:

```text
Đây là Python FLARE wrapper gốc, trên Jetson Nano thường mất khoảng 90-110s.
TensorRT engine đã được export/benchmark riêng, nhưng CLI match hiện vẫn dùng FLARE wrapper.
```

## 12. Trạng Thái Hoàn Thành Hiện Tại

Đã verified:

```text
Jetson deploy
server-side online dashboard static MVP + Jetson heartbeat pull
offline PyQt UI smoke
edge status
model artifact validation
sensor probe
sensor preview stream
mock raw registration
FLARE mock matching
completion audit JSON
real sensor capture/register
real sensor enrollment FLARE matching
```

Gate vật lý đã pass trong run hiện tại. Một run sensor thành công cần có:

```text
ok=true
saved_image=<path>
registered_enrollment.id=<id>
FLARE top-1 subject_id=<same subject>
```
