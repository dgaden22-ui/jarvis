"""Включить или выключить Wi-Fi и Bluetooth (без прав администратора)."""
import win_utils as w

NAME = "radio"
DESCRIPTION = ("включить или выключить Wi-Fi или Bluetooth. Аргумент: wifi on, wifi off, bluetooth on, bluetooth off. "
               "Предупреди пользователя: без Wi-Fi Джарвис не сможет думать, пока интернет не вернётся.")
EXAMPLE = "[[radio: bluetooth on]]"

SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioState,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$r = $radios | Where-Object { $_.Kind -eq '__KIND__' } | Select-Object -First 1
if (-not $r) { Write-Output 'NONE'; exit }
Await ($r.SetStateAsync('__STATE__')) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
Write-Output 'OK'
"""


def run(arg: str, ctx: dict):
    parts = arg.strip().lower().replace("-", "").split()
    if len(parts) != 2 or parts[0] not in ("wifi", "bluetooth") or parts[1] not in ("on", "off"):
        return "Не понял, что включить или выключить."
    kind = "WiFi" if parts[0] == "wifi" else "Bluetooth"
    state = "On" if parts[1] == "on" else "Off"
    try:
        out = w.powershell(SCRIPT.replace("__KIND__", kind).replace("__STATE__", state), timeout=20)
    except Exception:  # noqa: BLE001
        return f"Не получилось переключить {parts[0]}."
    if "NONE" in out:
        return "Bluetooth на этом компьютере не найден." if kind == "Bluetooth" else "Wi-Fi адаптер не найден."
    return None
