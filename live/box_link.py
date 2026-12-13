"""🔔 알림 상자(Arduino Uno)와 USB 시리얼로 이야기하기 + USB 포트 자동 찾기.

포트 자동 찾기: 꽂힌 USB 시리얼을 모두 열어 보고
  - "HELLO"에 READY,ALERTBOX 로 답하면 → 알림 상자
  - S,L,... / INFO,L,... 줄이 나오면     → 귀 ESP32 (L 또는 R)
상자가 없으면 ConsoleBox(화면에만 출력)로 대신한다.
"""
import threading
import time

try:
    import serial
    from serial.tools import list_ports
except ImportError:      # pyserial이 없어도 가짜 모드는 돌아가게
    serial = None
    list_ports = None


def all_ports():
    if list_ports is None:
        return []
    out = []
    for p in list_ports.comports():
        name = p.device
        if "Bluetooth" in (p.description or "") or name.startswith("/dev/ttyS") or name.startswith("/dev/ttyAMA") \
                or name.startswith("/dev/ttyTHS"):
            continue
        out.append(name)
    return sorted(out)


def probe(port, wait=2.2, listen=3.5):
    """→ ("box", ser, None) | ("ear", ser, "L"/"R") | (None, None, 이유)

    Uno R3는 포트를 열면 다시 켜지므로(약 2초) 기다렸다가 HELLO를 보낸다. 1.5초 뒤 한 번 더 보낸다.
    ESP32는 1초마다 S,L,... 줄을 보내므로 그냥 듣기만 해도 알 수 있다.
    """
    try:
        ser = serial.Serial(port, 115200, timeout=0.3)
    except Exception as e:
        return None, None, str(e)
    try:
        t_hello = time.time() + wait
        t_end = t_hello + listen
        sent = 0
        while time.time() < t_end:
            if (sent == 0 and time.time() >= t_hello) or (sent == 1 and time.time() >= t_hello + 1.5):
                ser.write(b"HELLO\n")
                sent += 1
            line = ser.readline().decode(errors="ignore").strip()
            p = line.split(",")
            if len(p) > 1 and p[0] == "READY" and p[1] == "ALERTBOX":
                return "box", ser, None
            if len(p) > 1 and p[0] in ("S", "INFO", "READY") and p[1] in ("L", "R"):
                return "ear", ser, p[1]
        ser.close()
        return None, None, "대답 없음"
    except Exception as e:
        try:
            ser.close()
        except Exception:
            pass
        return None, None, str(e)


def find_devices(ports=None, log=None):
    """여러 포트를 동시에 알아본다. → {"box": ser or None, "ear": [(ser, "L"), ...]}"""
    ports = ports if ports is not None else all_ports()
    found = {"box": None, "ear": []}
    if serial is None:
        if log:
            log.say("USB", "pyserial이 없어요 (pip install pyserial)")
        return found
    results = {}

    def job(p):
        results[p] = probe(p)

    ths = [threading.Thread(target=job, args=(p,), daemon=True) for p in ports]
    for t in ths:
        t.start()
    for t in ths:
        t.join(10)
    for p in ports:
        kind, ser, extra = results.get(p, (None, None, "시간 초과"))
        if kind == "box" and found["box"] is None:
            found["box"] = ser
            msg = "알림 상자"
        elif kind == "ear":
            found["ear"].append((ser, extra))
            msg = f"귀 ESP32 {extra}"
        else:
            msg = f"모름 ({extra})"
        if log:
            log.say("USB", f"{p}: {msg}")
    return found


class ConsoleBox:
    """상자가 없을 때: 상자에 보낼 명령을 화면에 보여 준다. /ack 3 으로 버튼 누름을 흉내 낼 수 있다."""

    real = False

    def __init__(self, log):
        self.log = log
        self.on_ack = lambda seat: None

    def send(self, line):
        self.log.say("상자(화면)", line)

    def start(self):
        pass

    def close(self):
        pass


class BoxLink(threading.Thread):
    real = True

    def __init__(self, ser, log, ping_sec=2.0):
        super().__init__(daemon=True)
        self.ser, self.log, self.ping_sec = ser, log, ping_sec
        self.wlock = threading.Lock()
        self.on_ack = lambda seat: None
        self.stop = threading.Event()
        self.last_rx = time.time()

    def send(self, line):
        with self.wlock:
            try:
                self.ser.write((line + "\n").encode())
            except Exception as e:
                self.log.say("상자", f"보내기 실패: {e}")
        if line != "PING":
            self.log.say("상자", f"→ {line}")

    def run(self):
        threading.Thread(target=self._pinger, daemon=True).start()
        while not self.stop.is_set():
            try:
                line = self.ser.readline().decode(errors="ignore").strip()
            except Exception as e:
                self.log.say("상자", f"연결 끊김: {e}")
                return
            if not line:
                continue
            self.last_rx = time.time()
            if line.startswith("ACK,"):
                try:
                    seat = int(line.split(",")[1])
                except ValueError:
                    continue
                self.log.say("상자", f"감독관이 버튼으로 {seat}번 확인함")
                self.on_ack(seat)
            elif line.startswith(("ERR", "LIST", "READY")):
                self.log.say("상자", f"← {line}")

    def _pinger(self):
        while not self.stop.is_set():
            self.send("PING")
            time.sleep(self.ping_sec)

    def close(self):
        self.stop.set()
        try:
            self.ser.close()
        except Exception:
            pass
