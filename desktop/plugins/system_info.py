"""Состояние компьютера: заряд, память, диск, процессор, интернет."""
import ctypes
import shutil
import socket
from ctypes import wintypes

import win_utils as w

NAME = "system_info"
DESCRIPTION = ("состояние компьютера; аргумент: battery (заряд), memory (оперативная память), disk (место на диске), "
               "cpu (загрузка процессора), internet (есть ли интернет), all (всё сразу). Результат будет произнесён сам.")
EXAMPLE = "[[system_info: battery]]"


class _Power(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]


class _Mem(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def battery() -> str:
    st = _Power()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st))
    pct = st.BatteryLifePercent & 0xFF
    if (st.BatteryFlag & 0xFF) == 128 or pct == 255:
        return "Батареи нет, компьютер работает от сети."
    plug = "заряжается" if st.ACLineStatus == 1 else "от батареи"
    return f"Заряд {pct} процентов, {plug}."


def memory() -> str:
    m = _Mem()
    m.dwLength = ctypes.sizeof(_Mem)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    total = m.ullTotalPhys / 2**30
    free = m.ullAvailPhys / 2**30
    return f"Память занята на {m.dwMemoryLoad} процентов, свободно {free:.1f} из {total:.0f} гигабайт."


def disk() -> str:
    u = shutil.disk_usage("C:\\")
    return f"На диске C свободно {u.free / 2**30:.0f} гигабайт из {u.total / 2**30:.0f}."


def cpu() -> str:
    out = w.powershell("(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average")
    return f"Процессор загружен на {round(float(out.replace(',', '.') or 0))} процентов."


def internet() -> str:
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=3):
            return "Интернет работает."
    except OSError:
        return "Интернета сейчас нет."


def run(arg: str, ctx: dict):
    a = arg.strip().lower()
    funcs = {"battery": battery, "memory": memory, "disk": disk, "cpu": cpu, "internet": internet}
    chosen = list(funcs.values()) if a in ("all", "") else [funcs[a]] if a in funcs else None
    if not chosen:
        return "Не понял, что проверить."
    parts = []
    for f in chosen:
        try:
            parts.append(f())
        except Exception:  # noqa: BLE001
            pass
    return " ".join(parts) or "Не удалось получить данные."
