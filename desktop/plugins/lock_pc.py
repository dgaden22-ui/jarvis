"""Заблокировать компьютер (как Win+L)."""
import ctypes

NAME = "lock_pc"
DESCRIPTION = "заблокировать экран компьютера, как Win+L; аргумент не нужен."
EXAMPLE = "[[lock_pc]]"


def run(arg: str, ctx: dict):
    ctypes.windll.user32.LockWorkStation()
    return None
