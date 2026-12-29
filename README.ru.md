# Reel Studio для Codex

[English](README.md) · [Формат проекта](plugins/reel-studio/skills/edit/references/timeline.md) · [Управление редактором](plugins/reel-studio/skills/edit/references/studio.md) · [Лицензия MIT](LICENSE)

Локальный видеоредактор для macOS с русским интерфейсом. Попроси Codex собрать первую версию ролика, открой таймлайн в браузере и поправь монтаж вручную. Редактор и экспорт работают и без Codex.

![Кадры Wild North с озером на рассвете, воздушным шаром над горами и маяком ночью](docs/wild-north.jpg)

В демо **Wild North** три сцены, шесть титров и звук волн. [Генератор](demo/make_demo.py) создаёт их на твоём Mac. Проект длится 10 секунд, в нём четыре дорожки. Можно менять титры, двигать клипы и настраивать анимацию.

## Первый запуск

Для настольного редактора и рендера нужны macOS 14 или новее, Xcode Command Line Tools со Swift, Python 3.9+ и FFmpeg с ffprobe, libx264 и AAC. Для WebM и предпросмотра прозрачного видео нужны libvpx-vp9 и libopus. Проверено на Mac с Apple silicon.

Если инструментов ещё нет, установи их командами `xcode-select --install` и `brew install ffmpeg` при наличии Homebrew. Затем выполни в Терминале

```sh
git clone https://github.com/TrafimBrokh/reel-studio-codex.git
cd reel-studio-codex
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install 'Pillow>=9.1'
./Reel-Studio.command
```

В следующий раз дважды нажми **Reel-Studio.command** в Finder. Откроется проект `work/wild-north/project.json` с последними сохранёнными изменениями. Команда `./Reel-Studio.command --new` создаёт пустой проект. Можно также указать путь к готовому проекту командой `./Reel-Studio.command "путь/к/project.json"`.

Для второго примера запусти `./Reel-Studio.command --showcase`. [Сценарий сборки](demo/make_showcase.py) создаёт ещё один проект с двумя переходами, маркерами, группами дорожек и звуковым эффектом при 25 кадрах/с. Переход Film Burn содержит яркую вспышку.

## Монтаж в браузере

1. Перетащи файлы в **Медиа** и добавь клипы на таймлайн. Потяни за край клипа, чтобы подрезать его. Клавиша **S** разрезает клип под курсором, **T** добавляет текст.
2. Выбери клип, открой **Параметры** и нажми **Ключ**. Перемести курсор и измени положение или масштаб. Редактор рассчитает промежуточные кадры.
3. Нажми пробел для просмотра. Стрелки переключают кадры, Shift со стрелками перемещает курсор на секунду. **⌘Z** отменяет последнее действие.
4. Нажми **⌘S** для сохранения проекта. Кнопка **Экспорт** создаёт MP4 в новой папке `exports/` рядом с проектом. Экспорт и сохранение работают отдельно.
5. Проверь итоговый файл. Цвет, шрифты, прозрачность и громкость выше 100% могут отличаться от предпросмотра. Дождись завершения экспорта и только потом останови сервер сочетанием Ctrl+C в Терминале.

Храни исходники и скрытую папку `.reel-studio` вместе с проектом. В JSON записаны ссылки на файлы. Удаление исходников нарушит монтаж.

## Установка в Codex

В корне репозитория выполни команды для Codex CLI с поддержкой плагинов.

```sh
codex plugin marketplace add "$PWD"
codex plugin add reel-studio@reel-studio-local
```

Для автоматических субтитров один раз выполни `sh plugins/reel-studio/skills/edit/scripts/setup-speech.sh`. Скрипт создаёт отдельное окружение с Python 3.10+ и загружает многоязычную модель Whisper base. Если нужно, укажи свой интерпретатор через переменную `PYTHON`. Рекомендуется Python 3.12. При наличии готового SRT этот шаг можно пропустить.

Открой новый чат в папке с записями. Для работы плагина нужен Python с Pillow. Если библиотека установлена только в окружении проекта, укажи Codex путь к `.venv/bin/python3`.

> $reel-studio:edit Смонтируй интервью из interview.mov. Убери длинные паузы и добавь субтитры на языке записи. Найди в demo.mp4 крупные планы телефона и вставь их поверх интервью без звука. Открой таймлайн для правок.

> $reel-studio:edit Отдели ведущего от фона, поставь на задний план studio.png и сохрани вертикальный MP4 1080×1920. Проверь края маски и склейки.

## Как пользоваться версией 3.0

В браузере можно вручную менять таймлайн. Для автоматического монтажа опиши результат в Codex. Подробные инструкции по ссылкам ниже содержат команды для запуска тех же инструментов из Терминала. Формат проекта остался прежним, `version: 2`.

> $reel-studio:edit Возьми темп и цвет из reference.mp4, собери ролик из клипов папки shots и сделай две версии с разными первыми кадрами. Сохрани обе и открой первую в редакторе.

> $reel-studio:edit Синхронизируй интервью с двух камер по речи. Сохрани звук основной камеры, убери шум, раздели реплики двух собеседников и подсвети произносимые слова. Проверь склейки и сделай MP4 в 25 кадров/с.

| Задача | Инструменты и ограничения |
| --- | --- |
| Собрать черновик | [Референс](plugins/reel-studio/skills/edit/references/stylematch.md) задаёт темп, примерный цвет, положение титров и динамику громкости. Можно [резать под бит](plugins/reel-studio/skills/edit/references/beats.md), [отобрать дубли](plugins/reel-studio/skills/edit/references/takes.md), [совместить камеры по речи](plugins/reel-studio/skills/edit/references/multicam.md) и [сравнить варианты](plugins/reel-studio/skills/edit/references/variations.md). Проверяй авторские повторы, паузы и синхронность губ. |
| Найти и удержать объект | [Поиск по смыслу](plugins/reel-studio/skills/edit/references/semantic.md) ранжирует кадры локально. В демо открой **Сцены** и введи `lighthouse at night`. После установки CLIP нажми **Найти по смыслу**. Для движения используй [кадрирование по лицу](plugins/reel-studio/skills/edit/references/reframe.md) или [трекер объекта](plugins/reel-studio/skills/edit/references/track.md). |
| Оформить ролик | [Шаблоны](plugins/reel-studio/skills/edit/references/templates.md) для интервью, продукта и путешествия, собственные макеты, [палитры и логотипы](plugins/reel-studio/skills/edit/references/brandkit.md). |
| Сделать переходы | [Плавное изменение скорости](plugins/reel-studio/skills/edit/references/ramp.md) и [пять переходов](plugins/reel-studio/skills/edit/references/transitions.md) с приближением, отдалением, сдвигом, засветкой и эффектом горящей плёнки. |
| Обработать изображение | [Маски с анимацией](plugins/reel-studio/skills/edit/references/paths.md), [мягкими краями и инверсией](plugins/reel-studio/skills/edit/references/alpha.md), [цветокоррекция и LUT](plugins/reel-studio/skills/edit/references/grade.md), [корректирующие слои](plugins/reel-studio/skills/edit/references/adjust.md). После изменения исходников или тайминга пересобери заранее отрисованные слои. |
| Добавить субтитры и графику | [Подсветка слов](plugins/reel-studio/skills/edit/references/karaoke.md), [разделение по голосам](plugins/reel-studio/skills/edit/references/speakers.md), [пять стилей и свои пресеты](plugins/reel-studio/skills/edit/references/caption_presets.md), [списки и выноски на React и Remotion](plugins/reel-studio/skills/edit/references/motion.md). Количество говорящих нужно задать. Одновременную речь проверяй вручную. |
| Свести звук | [Очистка речи](plugins/reel-studio/skills/edit/references/voice_clean.md), [озвучка](plugins/reel-studio/skills/edit/references/voiceover.md), [восемь встроенных эффектов](plugins/reel-studio/skills/edit/references/sfx.md), [звук по маркеру](plugins/reel-studio/skills/edit/references/sound_cue.md) и автоматическое приглушение фона под голос. |
| Сохранить правки | В **Микшере** можно назвать и сгруппировать дорожки, изменить громкость, включить Mute или Solo. **M** ставит маркер, **Звуки** добавляют эффект. В [истории версий](plugins/reel-studio/skills/edit/references/versions.md) выбери снимок, проверь его и нажми **⌘S**. Исходные видео хранятся отдельно. |

### Дополнительные модули

Устанавливай только нужные компоненты. Первичная загрузка моделей требует интернета. Для CLIP нужны зависимости из окружения распознавания речи или отдельная [установка](plugins/reel-studio/skills/edit/references/semantic.md). Для Remotion нужны Node.js и npm.

```sh
S="$PWD/plugins/reel-studio/skills/edit/scripts"
python3 -B "$S/semantic.py" setup
python3 -B "$S/voice_clean.py" --setup
python3 -B "$S/motion.py" setup
```

Создание [изображений](plugins/reel-studio/skills/edit/references/artwork.md) через ImageGen, [оригинальной музыки](plugins/reel-studio/skills/edit/references/score.md), речи и эффектов через Sound выполняет Codex при наличии соответствующего инструмента. Плагин подготавливает запрос и вставляет результат в монтаж. Для [поиска видео на Pexels](plugins/reel-studio/skills/edit/references/stock.md) нужен ключ. Файлы импортируются без звука.

### Телефон, рендер и подключение сервисов

- [Мобильное веб-приложение](plugins/reel-studio/skills/edit/references/mobile.md) позволяет подрезать и переставлять клипы, добавлять текст и сохранять черновики на устройстве. Для установки на телефон размести папку `mobile/` на своём HTTPS-сайте. Перенеси JSON и исходники на Mac для финального экспорта.
- [Удалённый рендер](plugins/reel-studio/skills/edit/references/cloud.md) выполняется на твоём втором или арендованном Mac. Когда сервер подтвердит запуск, можно закрыть ноутбук. Удалённый Mac должен оставаться включённым. Хостинг в комплект не входит.
- [REST API рендера](plugins/reel-studio/skills/edit/references/render_api.md) работает локально по токену. Доступны [схема OpenAPI](plugins/reel-studio/skills/edit/references/render.openapi.json) и [подписанные вебхуки](plugins/reel-studio/skills/edit/references/hooks.md). Внешний доступ настраивает владелец сервера.
- [Google Drive](plugins/reel-studio/skills/edit/references/gdrive.md) и [Dropbox](plugins/reel-studio/skills/edit/references/dropbox_media.md) поддерживают импорт и загрузку выбранных файлов. Отдельно доступны публикация в [YouTube](plugins/reel-studio/skills/edit/references/youtube_publish.md) и [Instagram](plugins/reel-studio/skills/edit/references/instagram.md), отправка в [черновики TikTok](plugins/reel-studio/skills/edit/references/tiktok.md) и [Direct Post](plugins/reel-studio/skills/edit/references/tiktok_publish.md).
- Статистика доступна для [YouTube](plugins/reel-studio/skills/edit/references/youtube_stats.md), [Instagram](plugins/reel-studio/skills/edit/references/ig_insights.md) и [TikTok](plugins/reel-studio/skills/edit/references/tiktok_stats.md). Инструменты для комментариев есть у [YouTube](plugins/reel-studio/skills/edit/references/youtube_comments.md), [Instagram](plugins/reel-studio/skills/edit/references/ig_comments.md) и [TikTok Business](plugins/reel-studio/skills/edit/references/tiktok_comments.md).

Интеграции требуют собственных разрешений и токенов. Для отдельных действий нужен бизнес-аккаунт или проверка приложения платформой. Сначала проверь локальный предпросмотр запроса. Для отправки файлов, публикации или ответа на комментарий нужно отдельное указание.

## Базовые возможности и ограничения

- [Поиск сцен](plugins/reel-studio/skills/edit/references/scenes.md) использует метки объектов, текст в кадре, речь и визуальное сходство. Короткое действие между выбранными кадрами может не попасть в индекс.
- [Удаление фона](plugins/reel-studio/skills/edit/references/matte.md) работает через Apple Vision. Можно получить прозрачный MOV или MP4 на однотонном фоне. Проверь волосы, руки и движущиеся предметы.
- [Таймлайн](plugins/reel-studio/skills/edit/references/timeline.md) поддерживает до 32 дорожек, маски, переходы, ключевые кадры, эффекты и изменение скорости. Экспорт идёт в SDR при 24, 25, 30, 50 или 60 кадрах/с. Сними выделение с клипа и выбери частоту в параметрах проекта. Через командную строку доступны WebM и автоматическое приглушение отдельной аудиодорожки под звук видео.
- [Очередь рендера](plugins/reel-studio/skills/edit/references/jobs.md) работает на этом Mac. При явном разрешении можно передать проект на свой второй Mac через SSH. В этом режиме оба компьютера должны оставаться на связи. Для автономной работы используй удалённый рендер, описанный выше.
- [Монтаж и проверка](plugins/reel-studio/skills/edit/references/edit.md) включают удаление пауз, синхронизацию SRT, обложки и проверку склеек. Также доступны [анимированные вставки](plugins/reel-studio/skills/edit/references/animation.md), [планирование съёмки](plugins/reel-studio/skills/edit/references/production.md) и [анализ публикаций](plugins/reel-studio/skills/edit/references/research.md).

Локальный редактор доступен на текущем Mac. Сохраняй адрес сессии, индексы сцен, записи, расшифровки и ключи в частном доступе. Для загрузки моделей, работы с Codex и внешними источниками может потребоваться интернет. Плагин сам ничего не публикует.

## Разработка и авторство

Запуск тестов из корня проекта — `python3 -B -m unittest discover -s tests -v`. Для каждой функции создай отдельную ветку и pull request.

Проект [TrafimBrokh](https://github.com/TrafimBrokh) основан на открытых скриптах и навыках [Reel Studio от Aiden Johnston](https://github.com/AidenJohnston/reel-studio/tree/c07939d43c32ed7559f3d85c7dd399b8f02b2ed7). Код распространяется по [лицензии MIT](LICENSE). Закрытые материалы курса исключены. Для сторонних программ и моделей действуют их собственные лицензии.
