"""API для карточки «Настроение» в окне Джарвиса (static/mood_v1.js): статистика эмоций и переключатель распознавания.
Данные считает camera/watch_user.py локально, видео никуда не отправляется."""
from __future__ import annotations

from pydantic import BaseModel


class ToggleIn(BaseModel):
    on: bool = True


def register(app, get_ctx=None):
    import camera_watch

    @app.get("/api/mood")
    def mood_stats():
        return camera_watch.stats()

    @app.post("/api/mood/toggle")
    def mood_toggle(body: ToggleIn):
        if body.on:
            if not camera_watch.installed():
                return {"ok": False, "error": "камера не готова"}
            camera_watch.set_flags(emotions=True)
            camera_watch.start()
        else:
            c = camera_watch.set_flags(emotions=False)
            if not c.get("presence"):
                camera_watch.stop()
        return {"ok": True}
