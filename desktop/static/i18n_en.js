// English window (config.json -> "language": "en-…"). The pages are written in Russian; this script, loaded first,
// replaces known Russian texts, titles and placeholders as they appear. Messages in the chat are never touched.
// To add a translation, put the exact Russian text into T (or a template into P).
(function () {
  "use strict";
  const T = {
    // ---------- sections and top bar
    "Чат": "Chat", "Браузер": "Browser", "Личное": "Personal", "Планы": "Plans", "Дети": "Kids", "Телеграм": "Telegram",
    "Дом": "Home", "Музыка": "Music", "Настройки": "Settings", "Скиллы": "Skills", "Телефон": "Phone", "Календарь": "Calendar",
    "Заметки": "Notes", "Панель": "Panel", "Панели": "Panels", "Разделы": "Sections", "Файлы": "Files", "Файл": "File",
    "Клиника": "Clinic", "Финансы": "Finance", "Камера": "Camera", "БРАУЗЕР": "BROWSER", "Сводка": "Summary", "Добрый день, сэр": "Good afternoon",
    "ЗАПУСК": "START", "Нажмите, чтобы активировать систему": "Press to activate the system",
    "Система загружается": "Starting up", "Поиск": "Search", "Корзина": "Trash", "Чаты": "Chats", "Проекты": "Projects",
    "+ Новый чат": "+ New chat", "Новый чат": "New chat", "+ Новый разговор": "+ New conversation", "＋ Новый": "＋ New",
    "Новый разговор": "New conversation", "История": "History", "История разговоров": "Conversation history", "⋮ Ещё": "⋮ More",
    "☰ Чаты и панели": "☰ Chats and panels", "Показать ещё": "Show more", "ИИ": "AI", "Авто": "Auto", "авто": "auto", "Авто:": "Auto:",
    "Агент": "Agent", "Агент:": "Agent:", "Агент: DeepSeek": "Agent: DeepSeek", "Агент: Claude · подписка": "Agent: Claude · subscription",
    "Агент: Claude · API": "Agent: Claude · API", "Claude · подписка": "Claude · subscription", "ChatGPT · подписка": "ChatGPT · subscription",
    "Кто отвечает в разговоре": "Who answers in the chat", "Какой ИИ отвечает": "Which AI answers", "Какой ИИ отвечает в разговоре": "Which AI answers in the chat",
    "Слушать": "Listen", "Слушаю…": "Listening…", "Слушаю": "Listening", "Думаю": "Thinking", "Думаю…": "Thinking…", "Говорю": "Speaking", "Выполняю": "Working",
    "Обрабатываю запрос…": "Working on it…", "Ищу в интернете…": "Searching the web…", "Читаю страницу…": "Reading a page…", "Работаю…": "Working…",
    "Смотрю файлы…": "Looking at the files…", "Слушаю, говорите": "Listening, go ahead", "Слушаю дополнение…": "Listening, go on…",
    "Микрофон выключен": "Microphone off", "Микрофон выключен · пробел — сказать один раз": "Microphone off · Space to speak once",
    "Скажите «Джарвис»": "Say “Jarvis”", "Включить микрофон": "Turn the microphone on", "Выключить микрофон": "Turn the microphone off",
    "Голосовой режим": "Voice mode", "Закончить разговор": "End the conversation", "Голос": "Voice", "Разговор": "Chat",
    "Спросите голосом — «Джарвис, …» — или напишите ниже. Подробные ответы будут здесь, вслух — только суть.":
      "Ask out loud — “Jarvis, …” — or type below. Detailed answers appear here; only the gist is spoken.",
    "Клик по шару — живой разговор, ещё раз — закончить": "Click the orb for a live conversation, click again to end it",
    "«Слушать» или пробел — сказать одну фразу": "“Listen” or Space — say one phrase",
    "Пока нет сохранённых разговоров.": "No saved conversations yet.", "Удалить этот разговор из истории?": "Delete this conversation from history?",
    "Продолжаем разговор": "Continuing the conversation", "Продолжаем разговор.": "Continuing the conversation.", "Начинаем новый разговор.": "Starting a new conversation.",
    "Не удалось открыть разговор.": "Couldn't open the conversation.", "Без названия": "Untitled", "Без проекта": "No project", "проект": "project",
    // ---------- chats and projects
    "Сегодня": "Today", "сегодня": "today", "сегодня,": "today,", "Завтра": "Tomorrow", "завтра": "tomorrow", "Вчера": "Yesterday", "вчера": "yesterday", "вчера,": "yesterday,",
    "Раньше": "Earlier", "На этой неделе": "This week", "В этом месяце": "This month", "Неделя": "Week", "Месяц": "Month", "неделя": "week",
    "Закреплённые": "Pinned", "Закреплён": "Pinned", "Закрепить": "Pin", "Открепить": "Unpin", "Переименовать": "Rename", "Переименовать чат": "Rename chat",
    "Переименовать проект": "Rename project", "Удалить": "Delete", "Удалить проект": "Delete project", "Удалить чат из истории": "Delete chat from history",
    "Удалить проект вместе с чатами": "Delete the project and its chats", "Перенести в проект": "Move to project", "Открыть": "Open", "Вернуть": "Restore",
    "Продолжить этот чат": "Continue this chat", "Создать проект": "Create a project", "Новый чат в проекте": "New chat in the project",
    "Новый чат в этом проекте": "New chat in this project", "Инструкции, память и файлы проекта": "Project instructions, memory and files",
    "Инструкции, память и файлы": "Instructions, memory and files", "Пока нет чатов": "No chats yet", "В проектах ничего не нашлось.": "Nothing found in projects.",
    "Проектов пока нет. Создайте проект кнопкой + или перенесите их из Claude.": "No projects yet. Create one with + or import them from Claude.",
    "Чатов вне проектов нет. Новый чат без проекта — кнопка + рядом с поиском.": "No chats outside projects. Use + next to the search to start one.",
    "Среди чатов без проекта ничего не нашлось.": "Nothing found among chats without a project.", "Найдено вне проектов": "Found outside projects",
    "Список чатов сейчас недоступен, сама беседа работает как обычно.": "The chat list is unavailable right now; the conversation itself works as usual.",
    "В этом чате пока нет сообщений. Напишите что-нибудь, и он начнётся.": "No messages in this chat yet. Write something to start it.",
    "Название проекта:": "Project name:", "Новое название проекта:": "New project name:", "Короткое описание (необязательно):": "Short description (optional):",
    "Название чата": "Chat name", "Название чата:": "Chat name:", "Чат в корзине": "Chat moved to trash", "К текущему чату": "To the current chat",
    "Вернуться к текущему разговору": "Back to the current conversation", "прошлый чат": "earlier chat", "другой чат": "another chat", "· сейчас": "· now",
    "Начат с телефона": "Started on the phone", "Перенесён из Claude": "Imported from Claude", "В этом чате появились новые сообщения": "New messages in this chat",
    "Проект": "Project", "База проекта": "Project knowledge", "Инструкции": "Instructions", "Память": "Memory", "Загрузить файлы": "Upload files", "Сохранить": "Save",
    "Как Джарвису вести себя в этом проекте: роль, стиль, правила, что учитывать. Действует в каждом чате проекта.":
      "How Jarvis should behave in this project: role, style, rules, things to consider. Applies to every chat of the project.",
    "Факты, которые Джарвис должен помнить в этом проекте: решения, размеры, имена, договорённости. По одному на строку.":
      "Facts Jarvis should remember in this project: decisions, sizes, names, agreements. One per line.",
    "Проекты и чаты": "Projects and chats", "Чаты и проекты": "Chats and projects", "Начать новый разговор": "Start a new conversation",
    "Перенести чаты из Claude": "Import chats from Claude", "Новый чат вне проектов": "New chat outside projects", "Поиск по чатам (Ctrl+F)": "Search chats (Ctrl+F)",
    "Поиск по чатам… (Esc — закрыть)": "Search chats… (Esc to close)", "Чаты и балансы": "Chats and balances", "Прошлые разговоры": "Past conversations", "Открыть этот чат": "Open this chat",
    "Показать чаты, «Сегодня», заметки и музыку поверх разговора": "Show chats, “Today”, notes and music over the conversation",
    "Показать или скрыть панели «Работа агента», заметки и музыку": "Show or hide the “Agent work”, notes and music panels",
    "Ещё: какие панели показывать, раскладка, настройки вида": "More: which panels to show, layout, view settings",
    "Настройки: голос, музыка, погода — вкладка правой панели": "Settings: voice, music, weather — a tab of the right panel",
    // ---------- agent
    "Работа агента": "Agent work", "Начать": "Start", "Агент сейчас свободен.": "The agent is free.", "Агент работает": "Agent is working",
    "Когда он возьмётся за задачу, здесь будут её этапы: что уже сделано (зачёркнуто), что делается сейчас и сколько это идёт.":
      "When it takes a task, its steps appear here: what is done (crossed out), what is happening now and for how long.",
    "Что делает агент: этапы задачи, текущее действие, сколько идёт": "What the agent is doing: steps, current action, time spent",
    "Новая задача агенту…": "New task for the agent…", "Новая задача агенту": "New task for the agent", "Агент и заметки": "Agent and notes", "Окно задачи агента": "Agent task window",
    "Какой агент выполняет задачи на компьютере": "Which agent works on the computer", "Кто выполняет задачи на компьютере": "Who works on the computer",
    "Модель Claude для агента": "Claude model for the agent", "Модель Claude": "Claude model", "Остановить": "Stop", "Стоп": "Stop", "Остановить агента": "Stop the agent",
    "Остановить работу агента": "Stop the agent", "Останавливаю…": "Stopping…", "Работает": "Working", "Остановлен": "Stopped", "Готово": "Done", "Не вышло": "Failed",
    "Сейчас": "Now", "Ответить": "Answer", "или ответьте своими словами…": "or answer in your own words…", "В очереди:": "Queued:", "Этап": "Step", "из": "of",
    "Показать отчёт целиком": "Show the full report", "Подробности (последние действия)": "Details (latest actions)", "Тред агента": "Agent thread", "Ко всем задачам": "All tasks",
    "Агент разбирается в задаче и составляет план…": "The agent is studying the task and making a plan…", "Сообщение агенту": "Message to the agent",
    "Агент свободен · здесь будут этапы его работы": "Agent is free · its steps will appear here", "Задачи агента": "Agent tasks",
    "Задача готова": "Task finished", "Задача не вышла": "Task failed", "Задача прервалась": "Task interrupted", "Агент ждёт ответа": "The agent is waiting for your answer",
    "Claude, а если он не отвечает — резервные ИИ по очереди": "Claude, and if it doesn't answer, the backup AIs in turn", "Только Claude, без резерва": "Claude only, no backup",
    "Claude по подписке (тот же вход, что у агента «Claude · подписка»): без доплаты, с поиском в интернете": "Claude subscription (same login as the agent): no extra cost, with web search",
    "Claude Code по подписке Claude: сложные задачи без доплаты (в пределах лимитов подписки)": "Claude Code on a Claude subscription: complex tasks at no extra cost (within the plan limits)",
    "Claude Code по API (ProxyAPI): платно за каждую задачу": "Claude Code via API: paid per task",
    "DeepSeek: простые и дешёвые задачи (поиск в интернете через Яндекс)": "DeepSeek: simple, cheap tasks",
    "Gemini: видит картинки, PDF, скриншоты и видео; браузер с просмотром страниц (через VPN)": "Gemini: sees images, PDFs, screenshots and video; browses pages",
    "ChatGPT по подписке (Codex): задачи на компьютере без доплаты, в пределах лимитов подписки": "ChatGPT subscription (Codex): computer tasks at no extra cost, within the plan limits",
    "не подключён": "not connected", "(резерв)": "(backup)", "Основной ИИ не отвечает — сейчас отвечает резервный": "The main AI isn't answering; a backup is answering now",
    // ---------- notes, calendar, music, systems
    "Напоминания и таймеры": "Reminders and timers", "Задачи YouGile": "YouGile tasks", "Ближайшее": "Coming up", "Открыть календарь": "Open calendar", "Архив": "Archive",
    "Пусто. Скажите: «Джарвис, запиши: …»": "Empty. Say “Jarvis, write down: …”", "Записать мысль… (Enter)": "Write down a thought… (Enter)", "Выполненные заметки": "Completed notes",
    "Новое событие": "New event", "＋ добавить задачу…": "＋ add a task…", "Событий нет": "No events", "Больше событий нет": "No more events", "весь день": "all day", "Весь день": "All day",
    "Загружаю…": "Loading…", "＋ событие": "＋ event", "В этот день событий нет.": "No events on this day.", "На сегодня больше событий нет.": "Nothing else today.",
    "На завтра событий нет.": "Nothing tomorrow.", "На ближайшую неделю событий нет.": "Nothing in the coming week.", "Предыдущий месяц": "Previous month", "Следующий месяц": "Next month",
    "К текущему месяцу": "To the current month", "Двойной щелчок — новое событие": "Double-click to add an event", "Начало": "Start", "Конец": "End", "Название": "Title", "Дата": "Date",
    "Место": "Place", "Необязательно": "Optional", "Добавить": "Add", "Не удалось загрузить календарь": "Couldn't load the calendar",
    "Календарь не подключён или ещё загружается. Подключить: файл «Подключить Google Календарь.bat».": "The calendar isn't connected or is still loading. To connect it, run “Подключить Google Календарь.bat”.",
    "Январь": "January", "Февраль": "February", "Март": "March", "Апрель": "April", "Май": "May", "Июнь": "June", "Июль": "July", "Август": "August",
    "Сентябрь": "September", "Октябрь": "October", "Ноябрь": "November", "Декабрь": "December", "Пн": "Mon", "Вт": "Tue", "Ср": "Wed", "Чт": "Thu", "Пт": "Fri", "Сб": "Sat", "Вс": "Sun",
    "Не играет": "Not playing", "Вкл": "Play", "Моя волна": "My Wave", "Любимые ⤮": "Favourites ⤮", "Предыдущий трек": "Previous track", "Пауза / продолжить": "Pause / resume",
    "Следующий трек": "Next track", "Включить музыку": "Play music", "Громкость": "Volume", "«Моя волна» Яндекса": "Yandex “My Wave”", "Любимые треки вперемешку": "Shuffle favourites",
    "Обновить список любимых": "Refresh favourites", "VPN-сервер": "VPN server", "Проверяю…": "Checking…", "Synology и бэкапы": "Synology and backups", "Запись встречи": "Meeting recording",
    "· «Джарвис, стоп запись»": "· “Jarvis, stop recording”", "Умный дом": "Smart home", "Системы": "Systems", "Телевизоры": "TVs", "Свет и устройства": "Lights and devices",
    "Колонки и сценарии": "Speakers and scenes", "Сводка и дом": "Summary and home", "Календарь Google": "Google Calendar", "Обновить погоду": "Refresh the weather", "Обновить": "Refresh",
    "Погода": "Weather", "сейчас": "now", "ощущается": "feels like", "м/с": "m/s", "ветер": "wind",
    "Настроение сегодня": "Mood today", "Распознавание выключено — по лицу ничего не считается.": "Recognition is off: nothing is read from your face.", "Включить распознавание": "Turn recognition on",
    "Мозг:": "Brain:", "· Голос:": "· Voice:", "· Умений:": "· Skills:", "· История:": "· History:", "записывается": "on", "не записывается": "off", "не настроен": "not set up",
    "голос браузера": "browser voice", "Microsoft (бесплатный)": "Microsoft (free)", "DeepSeek API (ключ)": "DeepSeek API (key)", "подписка Claude (через Claude Code)": "Claude subscription (via Claude Code)",
    // ---------- settings
    "Как ко мне обращаться": "How to address me", "Город для погоды": "City for the weather", "например, Екатеринбург": "for example, London", "▶ Прослушать": "▶ Preview",
    "Скорость голоса": "Voice speed", "Высота голоса": "Voice pitch", "Слушать после ответа": "Listen after an answer", "после каждого ответа": "after every answer",
    "только после вопроса": "only after a question", "нет": "no", "Сколько секунд слушать": "Seconds to listen", "в окне Джарвиса": "in the Jarvis window",
    "отдельным окном YouTube Music": "in a separate YouTube Music window", "Мини-шар": "Mini orb", "когда окно свёрнуто или закрыто": "when the window is minimised or closed",
    "только когда свёрнуто": "only when minimised", "всегда": "always", "не показывать": "never", "Поиск в интернете": "Web search", "включён (новости, курсы, статьи по ссылке)": "on (news, rates, articles by link)",
    "выключен (отвечает быстрее)": "off (answers faster)", "«Мозг»": "Brain", "сам выбирает (рекомендуется)": "chooses itself (recommended)", "всегда быстрый (haiku)": "always fast (haiku)",
    "всегда умный (sonnet)": "always smart (sonnet)", "Узнавать, кто пишет, по камере": "Recognise who is typing by camera", "включено (раз после перерыва)": "on (once after a break)",
    "выключено": "off", "Перерыв для проверки, минут": "Break before checking, minutes", "⟳ Перезапустить Джарвиса": "⟳ Restart Jarvis", "скрыто": "hidden",
    "Сворачивать пустые панели": "Collapse empty panels", "↺ Сбросить раскладку": "↺ Reset layout", "✥ Подсветить края окон": "✥ Highlight window edges", "Что я умею": "What I can do",
    "Перезапустить сервер Джарвиса. Окно обновится само, ничего нажимать не нужно.": "Restart the Jarvis server. The window refreshes by itself.", "Режим сна до": "Sleeping until", "Разбудить": "Wake up",
    "Окно двигается за заголовок или ручку ⋯ сверху. Бросьте его на другое окно — они поменяются местами; на свободное место — встанет туда. Размер меняется за любой край или угол (с Alt — только это окно, соседи не сдвигаются).":
      "Drag a panel by its title or the ⋯ handle. Drop it on another panel to swap them, or on free space to place it there. Resize by any edge or corner (with Alt, only that panel).",
    "Тяните окна за заголовок, края и углы · бросьте на другое окно — поменяются местами · Esc — готово": "Drag panels by title, edges and corners · drop on another to swap · Esc when done",
    "Потяните — переместить окно. Бросьте на другое окно — они поменяются местами": "Drag to move. Drop on another panel to swap them", "«Разговор» нельзя скрыть": "The chat can't be hidden",
    "Вид": "View", "Голос и ответы": "Voice and answers", "Скиллы и подключения": "Skills and connections", "Что умеет Джарвис": "What Jarvis can do", "Тема": "Theme",
    "Меняется только здесь, сама не переключается": "Changes only here, never by itself", "Ночная": "Dark", "Дневная": "Light", "Размер текста": "Text size", "Во всём окне": "Across the window",
    "Обычный": "Normal", "Крупный": "Large", "Уведомления Windows": "Windows notifications", "Проверить": "Test", "Разрешить": "Allow", "Включить": "Turn on",
    "Запрещены в браузере": "Blocked in the browser", "Когда задача агента готова или он ждёт ответа, а окно Джарвиса свёрнуто или закрыто другим": "When an agent task is done or needs an answer while the Jarvis window is hidden",
    "Удалённые чаты и задачи хранятся 30 дней": "Deleted chats and tasks are kept for 30 days", "Большой шар и субтитры на весь экран. Закрыть: Esc": "Big orb and subtitles on the full screen. Esc to close",
    "Прежний вид окна": "Classic window", "Вернуться сюда можно кнопкой «Новый вид» в шапке": "The “New look” button in the header brings you back", "Новый вид": "New look",
    "Инструкции, как Джарвису делать определённую работу": "Instructions for how Jarvis does a particular job", "Подключённые сервисы и инструменты": "Connected services and tools",
    "Приложение Джарвиса на телефоне": "Jarvis phone app", "Скиллы — инструкции «как делать» для всех агентов": "Skills: how-to instructions for all agents",
    "MCP — готовые плагины: подключённые серверы и их инструменты": "MCP: ready-made plugins, connected servers and their tools", "Встроенный браузер": "Built-in browser",
    "Учёба детей: репетитор на планшете — настройки, учебники, статистика": "Kids' studies: a tutor on the tablet — settings, textbooks, statistics",
    "Telegram: личные переписки, ответ с подсказкой ИИ (отправка — только кнопкой «Отправить»)": "Telegram: private chats with AI reply hints (sent only with the Send button)",
    "Чат, слова из переписки, файл или команда": "Chat, words from a conversation, file or command", "Команды": "Commands", "Требует внимания": "Needs attention", "Разобраться": "Look into it", "Скрыть": "Hide", "Скрыть до завтра": "Hide until tomorrow",
    // ---------- input, files, dialogs
    "Закрыть": "Close", "Закрыть (Esc)": "Close (Esc)", "Закрыть окно": "Close", "Закрыть окно (Esc)": "Close (Esc)", "Свернуть": "Collapse", "Отмена": "Cancel", "Отменить": "Cancel", "Отправить": "Send", "Отправить (Enter)": "Send (Enter)",
    "Назад": "Back", "‹ Назад": "‹ Back", "Вперёд": "Forward", "Копировать": "Copy", "копировать": "copy", "скопировано": "copied", "Скопировать текст ответа": "Copy the answer", "Скопировать": "Copy", "Скопировано": "Copied", "Не удалось скопировать": "Couldn't copy", "Скачать": "Download", "Убрать": "Remove", "МБ": "MB", "КБ": "KB", "ГБ": "GB", "ошибка": "error",
    "Прикрепить файл: фото, PDF, Word, Excel… (можно перетащить в чат или вставить Ctrl+V)": "Attach a file: photo, PDF, Word, Excel… (or drag it in, or paste with Ctrl+V)",
    "Живой разговор (Gemini Live): говорите свободно, можно перебивать": "Live conversation (Gemini Live): speak freely, interrupt any time",
    "Живой разговор с Gemini: нажмите и говорите, ещё раз — закончить": "Live conversation with Gemini: press and speak, press again to end",
    "Живой разговор · Gemini — говорите. Выход: та же кнопка, Esc или минута тишины": "Live conversation · Gemini — go ahead. To leave: the same button, Esc or a minute of silence",
    "Напишите Джарвису или скажите «Джарвис…»": "Message Jarvis or say “Jarvis…”", "Протокол встречи: записать разговор и сделать протокол": "Meeting minutes: record a conversation and write the minutes",
    "Закончить запись и сделать протокол": "Stop recording and write the minutes",
    "Ответы голосом. Нажмите, чтобы на написанные сообщения Джарвис отвечал молча": "Spoken answers. Press to have typed messages answered silently", "Выключить микрофон (Джарвис перестанет слушать)": "Turn the microphone off (Jarvis stops listening)",
    "Джарвис выслушает одну команду, звать его не нужно. Ещё раз — отменить. То же самое — пробел, когда курсор не в поле ввода": "Jarvis listens to one command without the wake word. Press again to cancel. Space does the same when you aren't typing",
    "Приложение на телефоне": "Phone app", "Проверяю связь…": "Checking the connection…", "Показать QR-код": "Show QR code",
    "Откройте приложение Джарвиса на телефоне → «Привязать» → наведите камеру на код. Код одноразовый и действует 10 минут.": "Open the Jarvis app on your phone → “Привязать” (Pair) → point the camera at the code. The code works once, for 10 minutes.",
    "Связь с телефоном ещё не настроена: в config.json нужен раздел remote, а в keys.env — RELAY_SECRET.": "The phone isn't set up yet: config.json needs a “remote” section and keys.env needs RELAY_SECRET.",
    "Просмотр файла": "File preview", "Версии": "Versions", "Открыть в программе": "Open in its app", "Закрыть файл": "Close the file", "Вернуть предыдущую версию файла. Нынешняя тоже сохранится": "Restore the previous version. The current one is kept too",
    "Потяните, чтобы изменить ширину. Двойной щелчок: как было": "Drag to resize. Double-click to reset", "Корзина Windows": "Recycle Bin",
    "Удалённое хранится 30 дней, потом исчезает само.": "Deleted items are kept for 30 days and then disappear.", "Сейчас здесь пусто.": "Nothing here.", "Удалить навсегда": "Delete forever", "Удалить навсегда?": "Delete forever?",
    // ---------- browser
    "Запускаю…": "Starting…", "Адрес или запрос в Google": "Address or Google search", "Добавить страницу в закладки": "Bookmark this page", "История (Ctrl+H)": "History (Ctrl+H)", "Расширения": "Extensions",
    "Блокировка рекламы": "Ad blocking", "Тёмные сайты": "Dark sites", "Открыть эту страницу в обычном Edge": "Open this page in regular Edge", "Кто выполняет задания в браузере": "Who carries out browser tasks",
    "Мельче (Ctrl + колесо вниз)": "Smaller (Ctrl + wheel down)", "Крупнее (Ctrl + колесо вверх)": "Larger (Ctrl + wheel up)", "Закрыть браузер (окно вернётся как было)": "Close the browser",
    "Ещё: поиск, пароли, расширения…": "More: search, passwords, extensions…", "Масштаб: щёлкните — подобрать под ширину панели": "Zoom: click to fit the panel",
    "Заполнить логин и пароль (сохранённые в браузере)": "Fill in the saved login and password",
    "Задание браузеру: «перескажи видео», «найди 3 цены и сравни», «скачай PDF»… (Enter)": "Task for the browser: “summarise this video”, “find 3 prices and compare”, “download the PDF”… (Enter)",
    // ---------- notices
    "Сервер Джарвиса не отвечает. Запустите start.bat.": "The Jarvis server isn't responding. Run start.bat.",
    "Мозг не подключён: установите Claude Code и войдите в подписку (см. ИНСТРУКЦИЯ.md).": "No AI connected: add a key to keys.env or sign in to Claude Code, then restart Jarvis. Simple commands work without it.",
    "Нет связи с сервером. Проверьте, что окно Джарвиса открыто.": "No connection to the server. Check that Jarvis is running.", "Нет связи с сервером": "No connection to the server",
    "Голос Джарвиса временно недоступен (нет связи с сервисом озвучки) — ответ показан текстом.": "The voice service is unreachable, so the answer is shown as text.",
    "Нет доступа к микрофону. Нажмите на значок замка слева от адреса и разрешите микрофон, затем обновите страницу.": "No access to the microphone. Click the lock icon next to the address, allow the microphone and reload the page.",
    "Джарвис не слышит: нет связи с сервисом распознавания речи (Google). Проверьте интернет; если включён VPN — попробуйте выключить его или, наоборот, включить.":
      "Jarvis can't hear you: the speech recognition service (Google) is unreachable. Check your internet connection or VPN.",
    "Джарвис не слышит: Windows не отдаёт звук с микрофона. Проверьте, что микрофон подключён и выбран в «Параметры → Система → Звук → Ввод». Если компьютер выходил из сна — перезапустите Джарвиса.":
      "Jarvis can't hear you: Windows provides no sound from the microphone. Check that it is connected and selected in Settings → System → Sound → Input. If the computer has just woken up, restart Jarvis.",
    // ---------- camera, MCP, kids, Telegram
    "Камера ·": "Camera ·", "Жесты": "Gestures", "Лицо": "Face", "Точки": "Points", "Сканировать QR": "Scan QR", "Камера запускается…": "Starting the camera…",
    "Видео + управление жестами": "Video + gesture control", "Рамка вокруг лица и имя": "Frame around the face and a name", "478 точек, моргания, поворот головы": "478 points, blinks, head turn",
    "Распознавать QR-коды и озвучивать содержимое": "Recognise QR codes and read them out", "Выключить камеру": "Turn the camera off",
    "MCP-серверы": "MCP servers", "MCP-серверы · готовые плагины": "MCP servers · ready-made plugins", "Подключено": "Connected", "Переподключить": "Reconnect", "Настройка — data/mcp.json": "Settings — data/mcp.json",
    "Формат как у Claude Desktop — можно вставить готовый блок из инструкции любого MCP-сервера. Программа:": "Same format as Claude Desktop: paste the block from any MCP server's instructions. A program:",
    "{\"command\": \"npx\", \"args\": [\"-y\", \"пакет\"]}": "{\"command\": \"npx\", \"args\": [\"-y\", \"package\"]}",
    "(нужен Node.js) или": "(needs Node.js) or", ". Сервер по сети:": ". A network server:", "— выключить,": "— turn off,", "— не спрашивать «да» перед изменениями.": "— don't ask for a “yes” before changes.",
    "Сохранить и подключить": "Save and connect", "Дети · Учёба": "Kids · Study", "Обзор": "Overview", "Занятия": "Lessons", "Учебники": "Textbooks",
    "Этот код вводится на планшете один раз при подключении": "Enter this code on the tablet once, when connecting", "Закрыть раздел (окно вернётся как было)": "Close the section",
    "Все": "All", "Непрочитанные": "Unread", "Выберите переписку слева": "Choose a chat on the left", "Задачи из переписки": "Tasks from the chat",
    "Переписка откроется здесь. Прочитанной она не помечается — в Телеграме останется непрочитанной.": "The chat opens here. It isn't marked as read and stays unread in Telegram.",
    "Переслать": "Forward", "Сохранить файлы": "Save files", "Отправить как файл (без сжатия)": "Send as a file (uncompressed)", "Голосовое": "Voice message", "Отправить голосовое": "Send voice message",
    "Подсказать ответ": "Suggest a reply", "Вернуть как было": "Undo", "ИИ найдёт в этой переписке просьбы и договорённости со сроками": "AI finds requests and agreements with deadlines in this chat",
    "Аудиозвонок: откроется Telegram — нажмите трубку": "Audio call: Telegram opens, press the handset", "Видеозвонок: откроется Telegram — нажмите камеру": "Video call: Telegram opens, press the camera",
    "Закрыть (окно Джарвиса вернётся как было)": "Close", "Подпись…": "Caption…", "Прикрепить файлы (или перетащите их в окно, или Ctrl+V картинку)": "Attach files (or drag them in, or paste an image with Ctrl+V)",
    "Записать голосовое (нажмите ещё раз, чтобы остановить). Отправится только кнопкой «Отправить голосовое»": "Record a voice message (press again to stop). It is sent only with “Send voice message”",
    "Написать сообщение… (уйдёт только по кнопке «Отправить»)": "Write a message… (sent only with the Send button)",
    "ИИ предложит 2–3 варианта по переписке (если в поле есть текст — учтёт его как подсказку)": "AI suggests 2–3 replies based on the chat (text in the field is used as a hint)",
    "Нажмите, чтобы включить звук Джарвиса": "Click to turn on Jarvis's sound", "День": "Day", "Моё": "Mine", "Семья": "Family", "Не получилось, попробуйте ещё раз.": "That didn't work, please try again.",
    "Google Календарь не подключён. Запустите «Подключить Google Календарь.bat».": "Google Calendar isn't connected. Run “Подключить Google Календарь.bat”.",
    "Не подключены. Запустите «Подключить телевизор.bat» в папке Джарвиса.": "Not connected. Run “Подключить телевизор.bat” in the Jarvis folder.",
    "Умный дом не подключён. Запустите «Подключить умный дом.bat».": "Smart home isn't connected. Run “Подключить умный дом.bat”.",
    "Схема:": "Setup:", "Один": "Single", "Учёба не запущена": "Study isn't running", "Учёба не отвечает": "Study isn't responding",
    "Репетитор для планшета запускается вместе с Джарвисом (умение": "The tablet tutor starts together with Jarvis (skill",
    "). Если Джарвис только что обновился — перезапустите его. Можно и вручную: «Учёба для планшета.bat» в папке Джарвиса.": "). If Jarvis has just been updated, restart it. Or run “Учёба для планшета.bat” in the Jarvis folder.",
    "⚠ Телеграм не подключён («Подключить Телеграм.bat»)": "⚠ Telegram isn't connected (run “Подключить Телеграм.bat”)",
    // ---------- the rest
    "Вернуть эту версию": "Restore this version", "К нынешней": "To the current one", "Клиника сегодня": "Clinic today", "Загружаю из 1С…": "Loading…",
    "Попросить Джарвиса рассказать о задачах": "Ask Jarvis about the tasks", "Попросить Джарвиса рассказать, кто написал": "Ask Jarvis who wrote", "Включи или выключи VPN": "Turn the VPN on or off",
    "Проверь Synology или бэкап": "Check Synology or the backup", "Пустые «Сегодня», заметки, календарь и неиграющая музыка занимают одну строку": "Empty “Today”, notes, calendar and silent music take one line",
    "Например: Ты помогаешь с проектом капы от храпа. Отвечай коротко, с цифрами. Материалы печатаем на…": "For example: You help with a 3D-printing project. Answer briefly, with numbers. We print on…",
    "- Коннекторы печатаем из эластичной смолы - Шаг регулировки — 1 мм": "- Connectors are printed in flexible resin",
    "В корзину на 30 дней. Готовые файлы останутся на месте": "To the trash for 30 days. Finished files stay where they are", "Приложить файл или фото (можно перетащить сюда или вставить Ctrl+V)": "Attach a file or photo (or drag it here, or paste with Ctrl+V)",
  };
  const DAY = { "пн": "Mon", "вт": "Tue", "ср": "Wed", "чт": "Thu", "пт": "Fri", "сб": "Sat", "вс": "Sun" };
  const P = [
    [/^авто (\d+%)$/, "auto $1"],
    [/^(пн|вт|ср|чт|пт|сб|вс) (\d+)$/, (m, a, b) => DAY[a] + " " + b],
    [/^Скажите «(.+)» или нажмите «Слушать»$/, "Say “$1” or press “Listen”"],
    [/^Напишите команду или скажите «(.+)…»$/, "Type a command or say “$1…”"],
    [/^Режим сна до (.+) · пробел — сказать$/, "Sleeping until $1 · Space to speak"],
    [/^(?:Доброй ночи|Добрый вечер), ([^.]+)$/, "Good evening, $1"], [/^Доброе утро, ([^.]+)$/, "Good morning, $1"], [/^Добрый день, ([^.]+)$/, "Good afternoon, $1"],
    [/^Голосовой ответ уйдёт в чат «(.*)»$/, "The spoken reply goes to the chat “$1”"], [/^Отвечаю в чате «(.*)»$/, "Answering in the chat “$1”"],
    [/^Удалить чат «(.*)» из истории\?$/, "Delete the chat “$1” from history?"], [/^Код: (.+)$/, "Code: $1"], [/^(\d+) мин$/, "$1 min"],
    [/^Шаг (\d+)…$/, "Step $1…"], [/^обновлено (\d+) мин назад$/, "updated $1 min ago"], [/^обновлено только что$/, "updated just now"], [/^обновлено в (.+)$/, "updated at $1"],
    [/^(\d+) реплик[аи]?$/, "$1 messages"], [/^Мозг: (.*) · Голос: (.*)$/, (m, a, b) => "Brain: " + tr(a) + " · Voice: " + tr(b)],
    [/^Этот браузер не умеет распознавать речь\. Откройте адрес (\S+) в Google Chrome.*$/, "This browser can't recognise speech. Open $1 in Google Chrome or Microsoft Edge. You can still type commands."],
  ];
  const CYR = /[А-Яа-яЁё]/;
  function tr(s) {
    if (!s || !CYR.test(s)) return s;
    const t = s.replace(/\s+/g, " ").trim();
    let en = Object.prototype.hasOwnProperty.call(T, t) ? T[t] : null;
    for (let i = 0; en === null && i < P.length; i++) if (P[i][0].test(t)) en = t.replace(P[i][0], P[i][1]);
    return en === null ? s : s.match(/^\s*/)[0] + en + s.match(/\s*$/)[0];
  }

  // what people and Jarvis wrote stays as it is
  const KEEP = ".msg, #transcript, pre, code, textarea, script, style, [contenteditable]";
  const ATTRS = ["title", "placeholder", "aria-label"];
  const kept = (e) => !!(e && e.closest && e.closest(KEEP) && !e.closest("#pendingMsg") && !(e.closest(".msg") && e.closest("button")));
  function text(n) { if (CYR.test(n.data) && !kept(n.parentElement)) { const v = tr(n.data); if (v !== n.data) n.data = v; } }
  function attrs(e) { for (const a of ATTRS) { const v = e.getAttribute(a); if (v && CYR.test(v)) { const x = tr(v); if (x !== v) e.setAttribute(a, x); } } }
  function walk(root) {
    if (root.nodeType === 3) { text(root); return; }
    if (root.nodeType !== 1) return;
    attrs(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n; (n = w.nextNode());) n.nodeType === 3 ? text(n) : attrs(n);
  }
  new MutationObserver((list) => {
    for (const m of list) {
      if (m.type === "childList") m.addedNodes.forEach(walk);
      else if (m.type === "characterData") text(m.target);
      else attrs(m.target);
    }
  }).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });

  // dates: the pages ask for "ru-RU" explicitly
  const LOC = window.JLANG || "en-US", loc = (l) => (l === "ru-RU" || l === "ru" ? LOC : l);
  for (const f of ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"]) {
    const old = Date.prototype[f];
    Date.prototype[f] = function (l, o) { return old.call(this, loc(l), o); };
  }
  const num = Number.prototype.toLocaleString;
  Number.prototype.toLocaleString = function (l, o) { return num.call(this, loc(l), o); };
  for (const f of ["confirm", "prompt", "alert"]) { const old = window[f].bind(window); window[f] = (m, ...a) => old(tr(String(m ?? "")), ...a); }

  window.JT = tr;
})();
