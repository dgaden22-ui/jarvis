"""Донастройка android/ после `flutter create` (запускается в GitHub Actions перед сборкой).

Работает и со старыми (build.gradle), и с новыми (build.gradle.kts) шаблонами Flutter.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
AND = APP / "android"
AGP, KOTLIN, GMS, GRADLE = "8.7.3", "2.1.0", "4.4.2", "8.10.2"
NDK = "27.0.12077973"


def first(*names: str) -> Path:
    for n in names:
        p = AND / n
        if p.exists():
            return p
    sys.exit(f"не найден ни один из файлов: {names}")


def sub(text: str, pattern: str, repl: str, what: str, count: int = 1, required: bool = True) -> str:
    new, n = re.subn(pattern, repl, text, count=count, flags=re.M)
    if n == 0 and required:
        sys.exit(f"patch: не нашёл место для «{what}»")
    return new


# ---------------------------------------------------------------- AndroidManifest
man = AND / "app/src/main/AndroidManifest.xml"
m = man.read_text(encoding="utf-8")
perms = ["android.permission.INTERNET", "android.permission.RECORD_AUDIO", "android.permission.CAMERA",
         "android.permission.POST_NOTIFICATIONS"]
add = "".join(f'    <uses-permission android:name="{p}"/>\n' for p in perms if p not in m)
m = sub(m, r"(<manifest[^>]*>\n)", r"\1" + add.replace("\\", "\\\\"), "permissions")
m = sub(m, r'android:label="[^"]*"', 'android:label="Джарвис"', "label")
if "android.speech.RecognitionService" not in m:
    q = ('    <queries>\n        <intent>\n            <action android:name="android.speech.RecognitionService"/>\n'
         '        </intent>\n    </queries>\n')
    if "<queries>" in m:
        m = m.replace("<queries>", "<queries>\n" + "\n".join(q.split("\n")[1:-2]), 1)
    else:
        m = m.replace("</manifest>", q + "</manifest>")

# ---- голос «Джарвис», функции телефона, плитка, виджет, чтение уведомлений
more = ["android.permission.FOREGROUND_SERVICE", "android.permission.FOREGROUND_SERVICE_MICROPHONE",
        "android.permission.WAKE_LOCK", "android.permission.RECEIVE_BOOT_COMPLETED",
        "android.permission.SYSTEM_ALERT_WINDOW", "android.permission.USE_FULL_SCREEN_INTENT",
        "android.permission.CALL_PHONE", "android.permission.READ_CONTACTS", "android.permission.READ_CALL_LOG",
        "android.permission.READ_PHONE_STATE", "android.permission.ANSWER_PHONE_CALLS", "android.permission.SEND_SMS",
        "android.permission.READ_CALENDAR", "android.permission.WRITE_CALENDAR",
        "android.permission.ACCESS_FINE_LOCATION", "android.permission.ACCESS_COARSE_LOCATION",
        "android.permission.ACCESS_NOTIFICATION_POLICY", "android.permission.WRITE_SETTINGS",
        "android.permission.MODIFY_AUDIO_SETTINGS", "android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS",
        "android.permission.VIBRATE", "com.android.alarm.permission.SET_ALARM",
        "android.permission.QUERY_ALL_PACKAGES", "android.permission.REQUEST_INSTALL_PACKAGES",
        "android.permission.READ_MEDIA_AUDIO", "android.permission.READ_EXTERNAL_STORAGE",
        "android.permission.USE_BIOMETRIC",
        "android.permission.FOREGROUND_SERVICE_DATA_SYNC", "android.permission.POST_PROMOTED_NOTIFICATIONS"]
add2 = "".join(f'    <uses-permission android:name="{p}"/>\n' for p in more if f'"{p}"' not in m)
m = sub(m, r"(<manifest[^>]*>\n)", r"\1" + add2, "permissions 2")
pk = "".join(f'        <package android:name="{x}"/>\n' for x in
             ["com.whatsapp", "ru.yandex.yandexnavi", "ru.yandex.yandexmaps", "ru.yandex.taxi",
              "com.google.android.youtube", "ru.yandex.music", "ru.dublgis.dgismobile"])
qs = ('        <intent>\n            <action android:name="android.intent.action.MAIN"/>\n'
      '            <category android:name="android.intent.category.LAUNCHER"/>\n        </intent>\n' + pk)
m = m.replace("<queries>", "<queries>\n" + qs.rstrip("\n"), 1)
comps = """
        <uses-library android:name="android.car" android:required="false"/>
        <service android:name=".WakeService" android:exported="false" android:foregroundServiceType="microphone"/>
        <service android:name=".AgentService" android:exported="false" android:foregroundServiceType="dataSync"/>
        <receiver android:name=".AgentReceiver" android:exported="false"/>
        <service android:name=".NotifListener" android:exported="true" android:label="Джарвис"
            android:permission="android.permission.BIND_NOTIFICATION_LISTENER_SERVICE">
            <intent-filter><action android:name="android.service.notification.NotificationListenerService"/></intent-filter>
        </service>
        <service android:name=".JarvisTile" android:exported="true" android:label="Джарвис" android:icon="@drawable/ic_tile"
            android:permission="android.permission.BIND_QUICK_SETTINGS_TILE">
            <intent-filter><action android:name="android.service.quicksettings.action.QS_TILE"/></intent-filter>
        </service>
        <receiver android:name=".JarvisWidget" android:exported="true" android:label="Джарвис">
            <intent-filter><action android:name="android.appwidget.action.APPWIDGET_UPDATE"/></intent-filter>
            <meta-data android:name="android.appwidget.provider" android:resource="@xml/jarvis_widget_info"/>
        </receiver>
        <receiver android:name=".BootReceiver" android:exported="true">
            <intent-filter><action android:name="android.intent.action.BOOT_COMPLETED"/></intent-filter>
        </receiver>
"""
if ".WakeService" not in m:
    m = sub(m, r"(\n\s*</application>)", comps.rstrip("\n").replace("\\", "\\\\") + r"\1", "components")
# ---- Android Auto: шар Джарвиса на экране машины (Car App Library, категория IOT)
car = """
        <service android:name=".CarService" android:exported="true">
            <intent-filter>
                <action android:name="androidx.car.app.CarAppService"/>
                <category android:name="androidx.car.app.category.IOT"/>
            </intent-filter>
        </service>
        <meta-data android:name="androidx.car.app.minCarApiLevel" android:value="1"/>
        <meta-data android:name="com.google.android.gms.car.application" android:resource="@xml/automotive_app_desc"/>
"""
if ".CarService" not in m:
    m = sub(m, r"(\n\s*</application>)", car.rstrip("\n") + r"\1", "android auto")
# ---- «Обвести»: Джарвис как цифровой помощник (снимок и текст экрана), плитка «Обвести»
circle = """
        <service android:name=".JarvisVIS" android:exported="true" android:label="Джарвис"
            android:permission="android.permission.BIND_VOICE_INTERACTION">
            <meta-data android:name="android.voice_interaction" android:resource="@xml/jarvis_interaction"/>
            <intent-filter><action android:name="android.service.voice.VoiceInteractionService"/></intent-filter>
        </service>
        <service android:name=".JarvisSessionService" android:exported="true"
            android:permission="android.permission.BIND_VOICE_INTERACTION"/>
        <service android:name=".JarvisRecognizer" android:exported="true" android:label="Джарвис">
            <intent-filter>
                <action android:name="android.speech.RecognitionService"/>
                <category android:name="android.intent.category.DEFAULT"/>
            </intent-filter>
            <meta-data android:name="android.speech" android:resource="@xml/jarvis_recognizer"/>
        </service>
        <service android:name=".JarvisCircleTile" android:exported="true" android:label="Обвести" android:icon="@drawable/ic_tile"
            android:permission="android.permission.BIND_QUICK_SETTINGS_TILE">
            <intent-filter><action android:name="android.service.quicksettings.action.QS_TILE"/></intent-filter>
        </service>
        <activity android:name=".CircleTrampoline" android:exported="false" android:excludeFromRecents="true"
            android:noHistory="true" android:taskAffinity="" android:theme="@android:style/Theme.Translucent.NoTitleBar"/>
"""
a11y = """
        <service android:name=".JarvisA11y" android:exported="true" android:label="Джарвис поверх приложений"
            android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE">
            <intent-filter><action android:name="android.accessibilityservice.AccessibilityService"/></intent-filter>
            <meta-data android:name="android.accessibilityservice" android:resource="@xml/jarvis_a11y"/>
        </service>
"""
noteshare = """
        <activity android:name=".NoteShare" android:exported="true" android:label="В заметки Джарвиса"
            android:excludeFromRecents="true" android:noHistory="true" android:taskAffinity=""
            android:theme="@android:style/Theme.Translucent.NoTitleBar">
            <intent-filter>
                <action android:name="android.intent.action.SEND"/>
                <category android:name="android.intent.category.DEFAULT"/>
                <data android:mimeType="text/plain"/>
            </intent-filter>
        </activity>
"""
# ---- здоровье и сон: Health Connect (чтение сна, шагов, пульса) + экран «зачем доступ»
hc_perms = ["android.permission.health.READ_SLEEP", "android.permission.health.READ_STEPS",
            "android.permission.health.READ_HEART_RATE", "android.permission.health.READ_RESTING_HEART_RATE",
            "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND"]
add3 = "".join(f'    <uses-permission android:name="{p}"/>\n' for p in hc_perms if f'"{p}"' not in m)
if add3:
    m = sub(m, r"(<manifest[^>]*>\n)", r"\1" + add3, "health permissions")
if "com.google.android.apps.healthdata" not in m:
    m = m.replace("<queries>", '<queries>\n        <package android:name="com.google.android.apps.healthdata"/>', 1)
health = """
        <activity android:name=".HealthRationale" android:exported="true" android:label="Джарвис и здоровье">
            <intent-filter><action android:name="androidx.health.ACTION_SHOW_PERMISSIONS_RATIONALE"/></intent-filter>
        </activity>
        <activity-alias android:name=".ViewPermissionUsageActivity" android:exported="true"
            android:targetActivity=".HealthRationale" android:permission="android.permission.START_VIEW_PERMISSION_USAGE">
            <intent-filter>
                <action android:name="android.intent.action.VIEW_PERMISSION_USAGE"/>
                <category android:name="android.intent.category.HEALTH_PERMISSIONS"/>
            </intent-filter>
        </activity-alias>
"""
if ".HealthRationale" not in m:
    m = sub(m, r"(\n\s*</application>)", health.rstrip("\n") + r"\1", "health rationale")
# ---- push (Firebase): канал по умолчанию — «Сообщения Джарвиса» (создаёт MainActivity)
fcm_meta = """
        <meta-data android:name="com.google.firebase.messaging.default_notification_channel_id" android:value="jarvis_push"/>
        <meta-data android:name="com.google.firebase.messaging.default_notification_icon" android:resource="@drawable/ic_tile"/>
        <meta-data android:name="com.google.firebase.messaging.default_notification_color" android:resource="@color/jarvis_notif"/>
"""
if "default_notification_channel_id" not in m:
    m = sub(m, r"(\n\s*</application>)", fcm_meta.rstrip("\n") + r"\1", "fcm channel")
if ".NoteShare" not in m:
    m = sub(m, r"(\n\s*</application>)", noteshare.rstrip("\n") + r"\1", "noteshare")
if ".JarvisA11y" not in m:
    m = sub(m, r"(\n\s*</application>)", a11y.rstrip("\n") + r"\1", "a11y")
if ".JarvisVIS" not in m:
    m = sub(m, r"(\n\s*</application>)", circle.rstrip("\n") + r"\1", "circle")
assist = """            <intent-filter>
                <action android:name="android.intent.action.ASSIST"/>
                <category android:name="android.intent.category.DEFAULT"/>
            </intent-filter>
            <intent-filter>
                <action android:name="android.intent.action.VOICE_COMMAND"/>
                <category android:name="android.intent.category.DEFAULT"/>
            </intent-filter>
"""
if "android.intent.action.ASSIST" not in m:
    m = sub(m, r"(\n\s*</activity>)", "\n" + assist.rstrip("\n") + r"\1", "assist")
# «Поделиться → Джарвис» из галереи, файлов, мессенджеров (фото, документы, текст, ссылки)
share = """            <intent-filter>
                <action android:name="android.intent.action.SEND"/>
                <category android:name="android.intent.category.DEFAULT"/>
                <data android:mimeType="*/*"/>
            </intent-filter>
            <intent-filter>
                <action android:name="android.intent.action.SEND_MULTIPLE"/>
                <category android:name="android.intent.category.DEFAULT"/>
                <data android:mimeType="*/*"/>
            </intent-filter>
"""
if "android.intent.action.SEND_MULTIPLE" not in m:
    m = sub(m, r"(\n\s*</activity>)", "\n" + share.rstrip("\n") + r"\1", "share")
man.write_text(m, encoding="utf-8")

# ---- свои исходники Kotlin и ресурсы (MainActivity, служба «Джарвис», действия телефона…)
src = APP / "android_src"
for f in (src / "kotlin").rglob("*.kt"):
    dst = AND / "app/src/main/kotlin" / f.relative_to(src / "kotlin")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(f, dst)
for old in (AND / "app/src/main/java").rglob("MainActivity.java") if (AND / "app/src/main/java").exists() else []:
    old.unlink()
for f in (src / "res").rglob("*"):
    if f.is_file():
        dst = AND / "app/src/main/res" / f.relative_to(src / "res")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(f, dst)
(AND / "app/proguard-rules.pro").write_text(
    "-keep class com.sun.jna.** { *; }\n-keepclassmembers class * extends com.sun.jna.** { public *; }\n"
    "-keep class org.vosk.** { *; }\n-keep class ai.onnxruntime.** { *; }\n-dontwarn java.awt.**\n", encoding="utf-8")

# ---------------------------------------------------------------- settings.gradle: версии плагинов
st = first("settings.gradle.kts", "settings.gradle")
s = st.read_text(encoding="utf-8")
kts = st.suffix == ".kts"
s = sub(s, r'(id\(?\s*"com\.android\.application"\)?\s+version\s+)"[^"]+"', rf'\1"{AGP}"', "AGP")
s = sub(s, r'(id\(?\s*"org\.jetbrains\.kotlin\.android"\)?\s+version\s+)"[^"]+"', rf'\1"{KOTLIN}"', "Kotlin")
if "com.google.gms.google-services" not in s:
    line = (f'    id("com.google.gms.google-services") version "{GMS}" apply false\n' if kts
            else f'    id "com.google.gms.google-services" version "{GMS}" apply false\n')
    s = sub(s, r'(id\(?\s*"org\.jetbrains\.kotlin\.android"\)?[^\n]*\n)', r"\1" + line, "google-services")
st.write_text(s, encoding="utf-8")

# ---------------------------------------------------------------- gradle wrapper
wr = AND / "gradle/wrapper/gradle-wrapper.properties"
w = wr.read_text(encoding="utf-8")
w = sub(w, r"gradle-[\d.]+-(all|bin)\.zip", f"gradle-{GRADLE}-all.zip", "gradle wrapper")
wr.write_text(w, encoding="utf-8")

# ---------------------------------------------------------------- app/build.gradle
ab = first("app/build.gradle.kts", "app/build.gradle")
a = ab.read_text(encoding="utf-8")
kts = ab.suffix == ".kts"
a = sub(a, r"(minSdk(?:Version)?\s*=?\s*)flutter\.minSdkVersion", r"\g<1>26", "minSdk")   # 26 — для Health Connect
a = sub(a, r"ndkVersion\s*=?\s*flutter\.ndkVersion", f'ndkVersion = "{NDK}"', "ndk", required=False)

# подпись постоянным ключом из app/signing (иначе обновление поверх старой версии не установится)
key_src = APP / "signing/key.properties"
if key_src.exists():
    shutil.copy(key_src, AND / "key.properties")
    if kts:
        head = 'import java.util.Properties\nimport java.io.FileInputStream\n\n'
        props = 'val keyProps = Properties().apply { load(FileInputStream(rootProject.file("key.properties"))) }\n\n'
        signing = ('    signingConfigs {\n        create("release") {\n'
                   '            keyAlias = keyProps["keyAlias"] as String\n'
                   '            keyPassword = keyProps["keyPassword"] as String\n'
                   '            storeFile = file(keyProps["storeFile"] as String)\n'
                   '            storePassword = keyProps["storePassword"] as String\n        }\n    }\n\n')
        a = head + a                                  # import — до блока plugins, val — после него
        a = sub(a, r"^(android\s*\{)", props + r"\1", "keyProps")
        a = sub(a, r"^(\s*)buildTypes\s*\{", signing + r"\1buildTypes {", "signingConfigs")
        a = sub(a, r'signingConfig\s*=\s*signingConfigs\.getByName\("debug"\)',
                'signingConfig = signingConfigs.getByName("release")', "release signing")
    else:
        head = ('def keyProps = new Properties()\nkeyProps.load(new FileInputStream(rootProject.file("key.properties")))\n\n')
        signing = ('    signingConfigs {\n        release {\n            keyAlias keyProps["keyAlias"]\n'
                   '            keyPassword keyProps["keyPassword"]\n            storeFile file(keyProps["storeFile"])\n'
                   '            storePassword keyProps["storePassword"]\n        }\n    }\n\n')
        a = sub(a, r"^(android\s*\{)", head + r"\1", "keyProps")
        a = sub(a, r"^(\s*)buildTypes\s*\{", signing + r"\1buildTypes {", "signingConfigs")
        a = sub(a, r"signingConfig\s*=?\s*signingConfigs\.debug", "signingConfig = signingConfigs.release",
                "release signing")

# Firebase — только если в сборку положили google-services.json
if "google-services" not in a:
    a += ('\nif (file("google-services.json").exists()) {\n    apply(plugin = "com.google.gms.google-services")\n}\n'
          if kts else
          '\nif (file("google-services.json").exists()) {\n    apply plugin: "com.google.gms.google-services"\n}\n')
if "connect-client" not in a:              # здоровье и сон (Health Connect)
    a += ('\ndependencies {\n    implementation("androidx.health.connect:connect-client:1.1.0-alpha11")\n'
          '    implementation("androidx.activity:activity-ktx:1.9.3")\n'
          '    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")\n}\n'
          if kts else
          "\ndependencies {\n    implementation 'androidx.health.connect:connect-client:1.1.0-alpha11'\n"
          "    implementation 'androidx.activity:activity-ktx:1.9.3'\n"
          "    implementation 'org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1'\n}\n")
if "vosk-android" not in a:
    a += ('\ndependencies {\n    implementation("com.alphacephei:vosk-android:0.3.47@aar")\n'
          '    implementation("net.java.dev.jna:jna:5.13.0@aar")\n    implementation("androidx.core:core-ktx:1.13.1")\n'
          '    implementation("androidx.car.app:app:1.4.0")\n'
          '    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.22.0")\n}\n'
          if kts else
          "\ndependencies {\n    implementation 'com.alphacephei:vosk-android:0.3.47@aar'\n"
          "    implementation 'net.java.dev.jna:jna:5.13.0@aar'\n    implementation 'androidx.core:core-ktx:1.13.1'\n"
          "    implementation 'androidx.car.app:app:1.4.0'\n"
          "    implementation 'com.microsoft.onnxruntime:onnxruntime-android:1.22.0'\n}\n")
ab.write_text(a, encoding="utf-8")
print("android/ донастроен:", ab.name, st.name)
