"""Автозаполнение паролей во встроенном браузере Джарвиса (10.12.2026).

Родное окошко автозаполнения Edge в фоновом режиме не видно, поэтому заполняем сами — ТОЛЬКО по нажатию 🔑 человеком
в окне браузера. Пароли берутся из хранилища самого профиля Edge (data/browser_profile: «Login Data», ключ из
«Local State», защищён Windows DPAPI текущего пользователя) и сразу вставляются в поля страницы.
Пароли не пишутся в журнал, не уходят в окно Джарвиса, агентам и ИИ — у агента этого инструмента нет.
"""
from __future__ import annotations

import base64
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import urlparse

FILL_JS = r"""([user, pw]) => {
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && !e.disabled && !e.readOnly; };
  const set = (e, v) => {
    const d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    e.focus(); d.set.call(e, v);
    e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true}));
  };
  const ins = [...document.querySelectorAll('input')].filter(vis);
  const pass = ins.find(e => e.type === 'password');
  const isUser = (e) => ['text', 'email', 'tel', ''].includes(e.type) &&
    !/search|поиск|captcha|code|otp/i.test((e.name || '') + (e.id || '') + (e.placeholder || ''));
  let user_el = null;
  const ae = document.activeElement;
  if (ae && ae.tagName === 'INPUT' && isUser(ae) && vis(ae)) user_el = ae;
  if (!user_el && pass) {
    const before = ins.slice(0, ins.indexOf(pass)).filter(isUser);
    const sameForm = before.filter(e => e.form && e.form === pass.form);
    user_el = (sameForm.length ? sameForm : before).pop() || null;
  }
  if (!user_el && !pass) user_el = ins.find(e => isUser(e) && /log|user|mail|phone|логин|почт|телеф/i.test((e.name||'')+(e.id||'')+(e.autocomplete||'')+(e.placeholder||''))) || null;
  let done = [];
  if (user_el && user) { set(user_el, user); done.push('user'); }
  if (pass && pw) { set(pass, pw); done.push('pass'); }
  return done;
}"""


FIELD_JS = r"""() => {
  const e = document.activeElement;
  if (!e || e.tagName !== 'INPUT') return null;
  const t = (e.type || 'text').toLowerCase();
  const hint = (e.name || '') + ' ' + (e.id || '') + ' ' + (e.autocomplete || '') + ' ' + (e.placeholder || '') + ' ' + (e.getAttribute('aria-label') || '');
  const isPass = t === 'password';
  const hasPass = !!document.querySelector('input[type=password]');
  const isUser = ['text', 'email', 'tel'].includes(t) && !/search|поиск|captcha|code|otp|sms/i.test(hint) &&
    (hasPass || /log|user|mail|phone|логин|почт|телеф|username/i.test(hint));
  if (!isPass && !isUser) return null;
  const r = e.getBoundingClientRect();
  return {x: r.left, y: r.top, w: r.width, h: r.height};
}"""


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _same_site(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b or a.endswith("." + b) or b.endswith("." + a):
        return True
    return a.split(".")[-2:] == b.split(".")[-2:] and len(a.split(".")) > 1


def _key(profile: Path) -> bytes:
    st = json.loads((profile / "Local State").read_text(encoding="utf-8"))
    enc = base64.b64decode(st["os_crypt"]["encrypted_key"])
    if enc[:5] != b"DPAPI":
        raise RuntimeError("неизвестный формат ключа")
    import win32crypt  # pywin32
    return win32crypt.CryptUnprotectData(enc[5:], None, None, None, 0)[1]


def _decrypt(key: bytes, blob: bytes) -> str:
    if blob[:3] in (b"v10", b"v11"):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(key).decrypt(blob[3:15], blob[15:], None).decode("utf-8", "replace")
    if blob[:3] == b"v20":
        raise RuntimeError("v20")
    import win32crypt
    return win32crypt.CryptUnprotectData(blob, None, None, None, 0)[1].decode("utf-8", "replace")


def _rows(profile: Path) -> list[tuple]:
    src = profile / "Default" / "Login Data"
    tmp = Path(tempfile.mkdtemp(prefix="jv_ld_"))
    try:
        dst = tmp / "ld"
        shutil.copy2(src, dst)
        con = sqlite3.connect(str(dst))
        try:
            return con.execute("SELECT origin_url, signon_realm, username_value, password_value FROM logins "
                               "WHERE blacklisted_by_user = 0").fetchall()
        finally:
            con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def accounts(profile: Path, page_url: str) -> list[dict]:
    """Учётки для сайта страницы: [{"user", "_pw"}]. _pw наружу (в окно, журнал, агентам) не отдаётся."""
    h = _host(page_url)
    if not h:
        return []
    key = _key(profile)
    out, seen = [], set()
    for origin, realm, user, blob in _rows(profile):
        if not _same_site(h, _host(realm or origin)):
            continue
        try:
            pw = _decrypt(key, blob)
        except RuntimeError as e:
            if str(e) == "v20":
                raise RuntimeError("Edge хранит пароли новым способом шифрования — Джарвис их не прочитает") from None
            continue
        except Exception:  # noqa: BLE001
            continue
        if (user, pw) in seen:
            continue
        seen.add((user, pw))
        out.append({"user": user or "", "_pw": pw, "exact": _host(realm or origin) == h})
    out.sort(key=lambda a: not a["exact"])
    return out


# ------------------------------------------------------------ своё хранилище (10.12, вечер)
# Chrome шифрует пароли аккаунта App-Bound-шифрованием (v20), а импорт CSV в фоновый Edge ничего не записал. Поэтому
# пароли из CSV Chrome кладутся в собственное хранилище Джарвиса: data/passwords.dpapi, зашифровано Windows DPAPI
# (открыть может только эта учётная запись Windows на этом ПК). На другом ПК после восстановления копии файл не
# прочитается — пароли нужно будет импортировать заново.
VAULT = Path(__file__).resolve().parent / "data" / "passwords.dpapi"


def _vault_read() -> list[dict]:
    try:
        raw = VAULT.read_bytes()
    except OSError:
        return []
    import win32crypt
    return json.loads(win32crypt.CryptUnprotectData(raw, None, None, None, 0)[1].decode("utf-8"))


def _vault_write(items: list[dict]):
    import win32crypt
    data = json.dumps(items, ensure_ascii=False).encode("utf-8")
    blob = win32crypt.CryptProtectData(data, "Jarvis passwords", None, None, None, 0)
    tmp = VAULT.with_suffix(".tmp")
    tmp.write_bytes(blob)
    tmp.replace(VAULT)


def import_csv(path: Path) -> int:
    """CSV из Chrome (name,url,username,password,note) → хранилище. Возвращает, сколько учёток теперь всего."""
    import csv
    items = _vault_read()
    have = {(i["host"], i["user"]) for i in items}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            row = {str(k or "").strip().lower(): v for k, v in row.items()}
            url, pw = (row.get("url") or "").strip(), row.get("password") or ""
            user = (row.get("username") or "").strip()
            h = _host(url)
            if not h or not pw:
                continue
            if (h, user) in have:
                for i in items:
                    if i["host"] == h and i["user"] == user:
                        i["pw"], i["url"] = pw, url
            else:
                items.append({"host": h, "url": url, "user": user, "pw": pw})
                have.add((h, user))
    _vault_write(items)
    return len(items)


_edge_accounts = accounts


def accounts(profile: Path, page_url: str) -> list[dict]:  # noqa: F811
    """Сначала своё хранилище, потом пароли, сохранённые в самом Edge."""
    h = _host(page_url)
    out = [{"user": i["user"], "_pw": i["pw"], "exact": i["host"] == h}
           for i in _vault_read() if _same_site(h, i["host"])]
    try:
        seen = {(a["user"], a["_pw"]) for a in out}
        out += [a for a in _edge_accounts(profile, page_url) if (a["user"], a["_pw"]) not in seen]
    except Exception:  # noqa: BLE001
        if not out:
            raise
    out.sort(key=lambda a: not a["exact"])
    return out
