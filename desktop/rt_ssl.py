"""Проверка HTTPS для сайтов Ростелекома и других российских сервисов.

Сертификаты api.cloudpbx.rt.ru выданы российским удостоверяющим центром (Russian Trusted Root CA),
которого нет в стандартном наборе Python. Положите файлы сертификатов (.crt/.cer/.pem, можно скачанные
из кабинета АТС: «Скачать сертификат API Виртуальной АТС») в папку data/certs — они будут добавлены
к стандартным, проверка подлинности останется включённой.
"""
from __future__ import annotations

import ssl
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CERTS = ROOT / "data" / "certs"


# Официальные сертификаты Минцифры (Госуслуги). Скачиваются один раз в data/certs.
GOV = {"russian_trusted_root_ca.crt": "https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt",
       "russian_trusted_sub_ca.crt": "https://gu-st.ru/content/lending/russian_trusted_sub_ca_pem.crt"}


def _fetch_gov():
    try:
        import httpx
    except ImportError:
        return
    CERTS.mkdir(parents=True, exist_ok=True)
    for name, url in GOV.items():
        f = CERTS / name
        if f.exists() and f.stat().st_size > 500:
            continue
        try:
            r = httpx.get(url, timeout=20, follow_redirects=True, trust_env=False)
            if r.status_code == 200 and b"BEGIN CERTIFICATE" in r.content:
                f.write_bytes(r.content)
                print(f"[сертификаты] скачан {name} с Госуслуг")
        except Exception as e:  # noqa: BLE001
            print(f"[сертификаты] не скачался {name}: {type(e).__name__}")


def context() -> ssl.SSLContext:
    _fetch_gov()
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001
        ctx = ssl.create_default_context()
    try:
        ctx.load_default_certs()                      # сертификаты Windows (если Минцифры уже установлен)
    except Exception:  # noqa: BLE001
        pass
    # в папке может лежать сам сертификат сайта (как «Сертификат API Виртуальной АТС»), а не корневой —
    # разрешаем считать доверенным и его
    if hasattr(ssl, "VERIFY_X509_PARTIAL_CHAIN"):
        ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    if CERTS.is_dir():
        for f in sorted(CERTS.iterdir()):
            if f.suffix.lower() not in (".crt", ".cer", ".pem"):
                continue
            data = f.read_bytes()
            try:
                if b"-----BEGIN CERTIFICATE-----" in data:
                    ctx.load_verify_locations(cadata=data.decode("ascii", "ignore"))
                else:
                    ctx.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(data))
            except Exception as e:  # noqa: BLE001
                print(f"[сертификаты] {f.name} не подошёл: {e}")
    st = ctx.cert_store_stats()
    print(f"[сертификаты] для Ростелекома: {st.get('x509', 0)} шт., в т.ч. из data/certs: "
          f"{', '.join(f.name for f in CERTS.glob('*.*') if f.suffix.lower() in ('.crt', '.cer', '.pem')) or 'нет'}")
    return ctx
