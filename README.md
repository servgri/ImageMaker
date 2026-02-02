# ImageStudio

Веб-студия для генерации и правки изображений и сборки 3D-меша по фото. Модели не запускаются локально: задачи уходят в **OpenRouter** и **Hugging Face Inference / Spaces**. Интерфейс на русском, тёмная тема, десктоп и телефон.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](#)
[![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask)](#)
[![Docker](https://img.shields.io/badge/Docker-slim-2496ED?logo=docker&logoColor=white)](#)
[![Port](https://img.shields.io/badge/port-5055-00f5ff)](#)

![Главный экран: генерация по тексту](docs/screenshots/studio-generate.png)

## Возможности

| Режим | Что делает | API |
|---|---|---|
| **Генерация** | Картинка по текстовому запросу | OpenRouter `/images` + chat, запасной путь HF `text_to_image` |
| **Редактирование** | Правка фото по промпту, маска опциональна | OpenRouter image edit / HF Qwen Space |
| **Удалить фон** | PNG с альфа-каналом | HF RMBG + Space, запасной путь OpenRouter |
| **Удалить объект** | Inpaint по маске | OpenRouter + blend / HF Space |
| **Убрать водяной знак** | Авто или по маске | тот же edit-контур |
| **3D-модель** | Mesh из фото | HF Space `hysts/TripoSR` |
| **Увеличить** | 2× / 4× | HF upscaler |

Прогресс задач идёт по SSE. Результаты складываются в галерею: скачать, открыть в просмотрщике, отправить в другой режим.

Форматы 3D: **GLB** всегда, **OBJ** собирается из GLB без Blender. **FBX** — только если на хосте установлен Blender.

## Стек

- **Backend:** Flask 3, Flask-SQLAlchemy, SQLite, gunicorn
- **Jobs:** in-process `ThreadPoolExecutor` + Server-Sent Events
- **APIs:** OpenRouter (генерация и правка), Hugging Face Inference Providers и Gradio Spaces (фон, 3D, запасной путь)
- **Frontend:** Jinja, vanilla JS, Tailwind CSS 3, Canvas-маска, `<model-viewer>`
- **Контейнер:** `python:3.12-slim-bookworm`, multi-stage, без apt, без локальных весов

## Архитектура

```mermaid
flowchart LR
  UI["Браузер<br/>Jinja + Tailwind + JS"] -->|REST / SSE| API["Flask 5055"]
  API --> Q["Очередь задач"]
  API --> DB[(SQLite)]
  API --> FS["data/uploads<br/>data/outputs"]
  Q --> Pipe["image_ops"]
  Pipe -->|генерация, правка| OR["OpenRouter"]
  Pipe -->|фон, 3D, fallback| HF["Hugging Face"]
  OR --> Pipe
  HF --> Pipe
  Pipe --> FS
  Q -->|progress| UI
```

`IMAGE_BACKEND=auto`: если задан `OPENROUTER_API_KEY`, генерация и правка идут в OpenRouter; удаление фона и 3D — через Hugging Face. Без ключа OpenRouter весь пайплайн работает на HF.

Очередь живёт в процессе gunicorn (1 worker). После рестарта незавершённые задачи помечаются как ошибка — их нужно запустить снова.

## UI

Рабочее место — одна страница `/studio`.

- **Десктоп:** галерея слева, панель параметров 320px справа, режим всегда на виду.
- **Телефон:** галерея на весь экран, кнопка «Параметры» открывает нижний sheet.
- Прозрачный PNG показывается на шахматке. 3D открывается в `<model-viewer>`.



![Мобильная вёрстка](docs/screenshots/studio-mobile.png)

## Быстрый старт

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux / macOS

pip install -r requirements.txt
copy .env.example .env          # cp .env.example .env
```

В `.env` нужен хотя бы один ключ:

```env
APP_PORT=5055
IMAGE_BACKEND=auto
OPENROUTER_API_KEY=sk-or-...
HF_TOKEN=hf_...
```

Ключи: [OpenRouter](https://openrouter.ai/keys), [Hugging Face](https://huggingface.co/settings/tokens).

```bash
python run.py
# http://127.0.0.1:5055/studio
```

Сборка CSS нужна только при правке стилей:

```bash
npm install
npm run build:css
```

## Docker и cloud.ru

Порт **5055**. На хосте демо не занимает `5678`, `8000`, `8088`, `3001`.

```bash
docker compose up --build
# http://127.0.0.1:5055/studio
```

Образ: pip в venv на этапе сборки, в runtime только venv + `run.py` + `app/`. Нет ffmpeg, Blender, Node, gcc и чекпоинтов. Процесс: gunicorn, 1 worker, 4 thread, timeout 600 с. Healthcheck: `GET /health` (SQLite + запись в `data/`).

На **cloud.ru** (Evolution / контейнер / VM):

1. Соберите образ: `docker build -t imagestudio:latest .`
2. Пробросьте порт **5055**.
3. Ключи только через секреты/env, не вшивайте в образ. `.env` в git не попадает.
4. Смонтируйте том на `/app/data` — SQLite и файлы результатов.
5. `restart: unless-stopped`, имя контейнера `imagestudio`.
6. Задайте `SECRET_KEY` и публичный `OPENROUTER_HTTP_REFERER`.

```bash
docker run -d --name imagestudio --restart unless-stopped \
  -p 5055:5055 \
  --env-file .env \
  -e APP_HOST=0.0.0.0 \
  -v $(pwd)/data:/app/data \
  imagestudio:latest
```

Демо без авторизации: не публикуйте порт в интернет без reverse-proxy с доступом по паролю или VPN.

## Структура

```text
app/
  routes/          # страницы, generate, jobs, assets
  services/
    inference/     # OpenRouter, HF, 3D Space
    generation_runner.py
    job_queue.py
    mesh_utils.py  # GLB → OBJ, опционально FBX
  templates/       # studio.html
  static/          # Tailwind CSS, JS, маска
docs/screenshots/
Dockerfile
docker-compose.yml
```

## Лицензия

MIT. Условия OpenRouter и Hugging Face на используемые модели действуют отдельно.
