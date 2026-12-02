"""Restart a stopped Central V2 using the configured bootloader identity."""

from pathlib import Path
import json
import re
import subprocess
import sys
import time


def fail(message):
    raise SystemExit(f"中央V2再起動: {message}")


try:
    import serial
except ImportError:
    serial = None


APP_USB_ID = ("cafe", "4001")
DFU_USB_ID = ("0483", "df11")
APP_PRODUCT = "Central V2 CAN FD Monitor"
TTY_CLASS = Path("/sys/class/tty")
USB_DEVICES = Path("/sys/bus/usb/devices")


def attribute(device, name):
    try:
        return (device / name).read_text(encoding="utf-8").strip()
    except (FileNotFoundError, NotADirectoryError):
        # A device can disappear during enumeration.
        return None


def usb_id(device):
    return attribute(device, "idVendor"), attribute(device, "idProduct")


def app_ports(usb_path=None):
    ports = []
    for tty in TTY_CLASS.glob("ttyACM*"):
        usb_interface = (tty / "device").resolve()
        for device in usb_interface.parents:
            if usb_id(device) != APP_USB_ID or attribute(device, "product") != APP_PRODUCT:
                continue
            if usb_path is None or device.name == usb_path:
                ports.append((Path("/dev") / tty.name, device.name, attribute(device, "devnum")))
            break
    return ports


def idle_link(port, *, target=None):
    try:
        with serial.Serial(str(port), 115200, timeout=0.2, write_timeout=0.5, exclusive=True) as link:
            link.reset_input_buffer()
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                try:
                    status = json.loads(link.readline(1024))
                except ValueError:
                    continue
                if not isinstance(status, dict) or status.get("monitor") != 2:
                    continue
                if type(status.get("motor_en")) is not int or status["motor_en"] != 0:
                    fail("motor_en=0を確認できません。運転を停止し、中央V2のモーター許可を確認してください。")
                if status.get("port") != "idle":
                    continue
                if target is not None:
                    if app_ports() != [target]:
                        fail("確認中に中央V2のUSB接続が変わりました。接続を確認してください。")
                    command = b"reboot-dfu\n"
                    if link.write(command) != len(command):
                        fail("再起動コマンドを送信しきれません。USB接続を確認してください。")
                    link.flush()
                return
    except (OSError, serial.SerialException) as error:
        fail(f"{port}で通信できません。USB接続、シリアル権限、運転ツールの終了を確認してください。({error})")
    fail("中央V2のidle状態を受信できません。運転ツールを終了し、USB接続を確認してください。")


def wait_for(probe, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        time.sleep(0.2)
    return None


def dfu_present(usb_device, dfu_serial):
    if usb_id(usb_device) != DFU_USB_ID:
        return False
    serial_number = attribute(usb_device, "serial")
    if not serial_number:
        return False
    if serial_number != dfu_serial:
        fail("同じUSBポートに現れたDFUのシリアルが設定と一致しません。中央基板とCENTRAL_V2_DFU_SERIALを照合してください。")
    return True


def returned_port(usb_path, original_devnum):
    ports = app_ports(usb_path)
    if len(ports) > 1:
        fail("再起動後に同じUSBポートで複数の中央V2 CDCを検出しました。USB接続を確認してください。")
    if ports and ports[0][2] is not None and ports[0][2] != original_devnum:
        return ports[0][0]
    return None


def restart(dfu, log_path, dfu_serial):
    if serial is None:
        fail("pyserialを読み込めません。準備済みの.venvとtools/linux/requirements.txtを確認してください。")
    if not re.fullmatch(r"[0-9A-Fa-f]{12}", dfu_serial):
        fail("CENTRAL_V2_DFU_SERIALに対象の12桁のDFUシリアルを設定してください。")

    # Check that the local executable starts before asking the central board to enter DFU.
    try:
        log = open(log_path, "a", encoding="utf-8")
    except OSError as error:
        fail(f"再起動ログに書き込めません。保存先を確認してください。({error})")
    with log:
        try:
            log.write("\n--- Central V2 restart ---\n")
            log.flush()
            subprocess.run([dfu, "--version"], stdout=log, stderr=log, timeout=5, check=True)
        except (OSError, subprocess.SubprocessError) as error:
            fail(f"dfu-utilを起動できません。実行ファイルと再起動ログを確認してください。({error})")

        ports = app_ports()
        if len(ports) != 1:
            fail(f"中央V2のUSB CDCが{len(ports)}台見つかりました。対象の中央V2を1台だけ接続してください。")
        target = ports[0]
        port, usb_path, original_devnum = target
        if original_devnum is None or not re.fullmatch(r"\d+-\d+(?:\.\d+)*", usb_path):
            fail("中央V2の物理USBポートを確認できません。USB接続を確認してください。")
        usb_device = USB_DEVICES / usb_path

        idle_link(port, target=target)
        print("中央V2のidle・motor_en=0を確認し、再起動を要求しました。", flush=True)
        if not wait_for(lambda: dfu_present(usb_device, dfu_serial), 5):
            fail("同じUSBポートで中央V2のDFUを確認できません。中央基板とUSB接続を確認してください。")

        # Only ask the bootloader to jump to the application. No image is passed.
        leave = [dfu, "-d", "0483:df11", "-p", usb_path, "-S", dfu_serial,
                 "-a", "0", "-s", "0x08000000:leave"]
        for _ in range(3):
            if dfu_present(usb_device, dfu_serial):
                try:
                    subprocess.run(leave, stdout=log, stderr=log, timeout=5)
                except (OSError, subprocess.SubprocessError) as error:
                    print(error, file=log, flush=True)
            if new_port := wait_for(lambda: returned_port(usb_path, original_devnum), 6):
                idle_link(new_port)
                print("中央V2の再起動後のidle・motor_en=0を確認しました。")
                break
            if not dfu_present(usb_device, dfu_serial):
                fail("DFU離脱後に中央V2のUSB CDCが戻りません。USB接続と再起動ログを確認してください。")
        else:
            fail(f"中央V2がDFUに残っています。USBアクセス権限と再起動ログを確認してください。({log_path})")


if __name__ == "__main__":
    restart(*sys.argv[1:])
