"""Яркость экрана (обычно работает на ноутбуках; у внешних мониторов — кнопками на самом мониторе)."""
import win_utils as w

NAME = "brightness"
DESCRIPTION = "яркость экрана; аргумент — число от 0 до 100, или up (ярче), down (темнее)."
EXAMPLE = "[[brightness: 60]]"


def _current() -> int:
    out = w.powershell("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness")
    return int(out.split()[0])


def run(arg: str, ctx: dict):
    a = arg.strip().lower().rstrip("%")
    try:
        if a.isdigit():
            level = int(a)
        elif a in ("up", "ярче"):
            level = _current() + 20
        elif a in ("down", "темнее"):
            level = _current() - 20
        else:
            return "Не понял, какую яркость поставить."
        level = max(0, min(100, level))
        w.powershell("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods)"
                     f" | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={level}}}")
        return None
    except Exception:  # noqa: BLE001
        return "Яркость этого экрана нельзя менять программно — обычно так у настольных мониторов."
