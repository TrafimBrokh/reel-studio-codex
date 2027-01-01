# Reel Studio для Codex

[Сайт](https://reel-studio-codex.trafim-brokh.chatgpt.site/?lang=ru) · [Галерея](https://reel-studio-codex.trafim-brokh.chatgpt.site/?lang=ru#gallery) · [Демо до и после](site/media/review-demo.mp4) · [![Reel Studio checks](https://github.com/TrafimBrokh/reel-studio-codex/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/TrafimBrokh/reel-studio-codex/actions/workflows/checks.yml)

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

Для обновления уже установленного плагина обнови локальную копию проекта и повтори `codex plugin add reel-studio@reel-studio-local`.

Для автоматических субтитров один раз выполни `sh plugins/reel-studio/skills/edit/scripts/setup-speech.sh`. Скрипт создаёт отдельное окружение с Python 3.10+ и загружает многоязычную модель Whisper base. Если нужно, укажи свой интерпретатор через переменную `PYTHON`. Рекомендуется Python 3.12. При наличии готового SRT этот шаг можно пропустить.

Открой новый чат в папке с записями. Для работы плагина нужен Python с Pillow. Если библиотека установлена только в окружении проекта, укажи Codex путь к `.venv/bin/python3`.

> $reel-studio:edit Смонтируй интервью из interview.mov. Убери длинные паузы и добавь субтитры на языке записи. Найди в demo.mp4 крупные планы телефона и вставь их поверх интервью без звука. Открой таймлайн для правок.

> $reel-studio:edit Отдели ведущего от фона, поставь на задний план studio.png и сохрани вертикальный MP4 1080×1920. Проверь края маски и склейки.

## Reel Studio 10.0 · Монтаж по речи

Попробуй на записи, где одна реплика звучит дважды.

> $reel-studio:producer Выбери более выразительный дубль. Подстрой первые пять секунд под речь и движение в кадре. Покажи на графике обе цифры в тот момент, когда я их называю. Проверь готовую инструкцию и предложи правки.

[Все шесть шагов монтажа](docs/production.md#editing-quality). Оценки подачи и настроения музыки приблизительные. Для анализа подходят локальные записи, на использование которых есть разрешение. Список критериев доступен без сети. Отправка ролика в Gemini и применение правок требуют отдельных подтверждений.

## Reel Studio 9.0 · Библиотека канала

[Библиотека](plugins/reel-studio/skills/edit/references/production_library.md) хранит выбранные выводы с источниками, сценарии, сведения о кадрах и замечания с таймкодами. Перед новым выпуском Producer находит подходящие записи. Для сравнения результатов нужны твои данные за сопоставимые периоды. [261 двуязычный пример](plugins/reel-studio/skills/edit/references/hook-examples.md) поможет написать вступление. Эффективность этих вариантов на аудитории не измерялась.

> $reel-studio:library Создай локальный канал с агентами. Сравни посты из моей таблицы, проверь выбранные мной видео без звука и сохрани выводы с источниками. Подготовь следующий выпуск с примерами кадров.

В проект можно добавить [четыре роли](plugins/reel-studio/skills/edit/references/channel_workspace.md). Продюсер ведёт монтаж, исследователь проверяет выводы, библиотекарь размечает кадры, рецензент смотрит экспорт. Они работают во время сессии Codex. Фонового наблюдения за папками нет.

## От сценария до выпуска

[Producer](plugins/reel-studio/skills/producer/SKILL.md) ведёт ролик целиком. Для одной задачи можно вызвать [любой из 14 навыков](docs/production.md).

> $reel-studio:producer Собери из моих дублей инструкцию по завариванию кофе на 30 секунд. Сначала покажи черновик с голосом. После согласования добавь схему в такт объяснению, проверь экспорт, подготовь три обложки и тексты для публикаций. Всё делай локально.

- **Подготовка.** Сравни [успешные и обычные посты одного аккаунта](plugins/reel-studio/skills/edit/references/competitors.md). Получи [пять вариантов начала и план съёмки](plugins/reel-studio/skills/edit/references/screenplay.md). Выбери [сохранённые правила канала](plugins/reel-studio/skills/edit/references/director_memory.md).
- **Монтаж.** Найди [кадр под реплику](plugins/reel-studio/skills/sourcing/SKILL.md). Добавь [график, схему, сравнение, пошаговую инструкцию или инфографику](plugins/reel-studio/skills/edit/references/hyperframes.md) под слоем субтитров.
- **Проверка.** За [первые восемь секунд](plugins/reel-studio/skills/edit/references/opening_review.md) редактор покажет по четыре кадра в секунду, затем до одного кадра в секунду. [Gemini](plugins/reel-studio/skills/edit/references/gemini_review.md) может сверить каждую реплику с изображением и звуком. Видео и текст отправляются по отдельному согласию. Google может взять плату за запрос.
- **Выпуск.** Сравни [три обложки](plugins/reel-studio/skills/edit/references/covers.md) в разных форматах и подготовь [тексты, теги и календарь](plugins/reel-studio/skills/edit/references/publish_kit.md) для Instagram Reels, TikTok и YouTube Shorts. Пакет сохраняется локально без публикации.

## Reel Studio 7.0 · Producer

> $reel-studio:producer Собери вертикальный ролик на 30 секунд из записей в этой папке. Сначала покажи монтаж с голосом без графики. После согласования выдели главную цифру анимацией HyperFrames, проверь экспорт и покажи правки.

1. [Producer](plugins/reel-studio/skills/producer/SKILL.md) читает [описание канала](plugins/reel-studio/skills/edit/assets/brand.example.md), пишет сценарий и подбирает дубли. Посмотри [черновик](plugins/reel-studio/skills/edit/references/producer.md) и список исходных фрагментов с таймкодами. Если хочешь доверить выбор монтажа Codex, укажи это в запросе.
2. К согласованной речи добавляются перебивки и субтитры. [HyperFrames](plugins/reel-studio/skills/edit/references/hyperframes.md) создаёт анимированные заголовки и карточки с числами или индикатором прогресса. Сохраняет редактируемый HTML и вертикальный MP4 без звука. Для рендера нужны Node 22.19+, npm и Chrome. Один раз выполни `python3 -B plugins/reel-studio/skills/edit/scripts/hyperframes.py setup`. Для прозрачной графики доступен [Remotion](plugins/reel-studio/skills/edit/references/motion.md).
3. После экспорта открой `review.md`, посмотри [карту кадров](plugins/reel-studio/skills/edit/references/producer_frames.md) и прослушай отмеченные фрагменты. Автоматические правки можно проверить на отдельной копии. При следующем экспорте той же версии параметр `--compare` покажет, как изменилось число технических замечаний.
4. Для [разбора в Gemini](plugins/reel-studio/skills/edit/references/gemini_review.md) открой [Connect-Gemini.command](Connect-Gemini.command) и вставь ключ из [Google AI Studio](https://aistudio.google.com/apikey) в окно на Mac. Программа проверит доступ к модели без загрузки видео и сохранит ключ в Связке ключей macOS. Также можно задать `GEMINI_API_KEY` в окружении сервера. В [панели проверки](plugins/reel-studio/skills/edit/references/studio_review.md) выбери **Разобрать весь ролик в Google Gemini**. Подтверждение разрешает отправить в Google выбранный MP4 целиком, включая речь и текст в кадре. Возможна плата за API. Каждую отправку нужно подтвердить отдельно. Без ключа доступны локальные проверки и карта кадров.

## Reel Studio 6.0

В редакторе открой **Инструменты → Проект → Проверка ролика**. Можно начать с текущего монтажа или нажать **Проверить** после полного экспорта. Клик по замечанию перемещает плеер к нужному кадру. Сравни версии, нажми **Применить к монтажу** и сохрани результат. Клавиши **⌘Z** отменяют все правки проверки за один шаг.

> $reel-studio:edit Проверь готовый ролик по кадрам, исправь обрезанные титры в отдельной копии и покажи разницу. Оцени, как меняется темп в первые десять секунд.

- [Панель редактора](plugins/reel-studio/skills/edit/references/studio_review.md) и [общий отчёт](plugins/reel-studio/skills/edit/references/film_review.md) показывают замечания с таймкодами и сохраняют HTML и JSON на Mac.
- [Проверка кадров](plugins/reel-studio/skills/edit/references/visual_qa.md) отмечает возможные вспышки, зависания, засветку, чёрные кадры и проблемы с титрами. [Apple Vision](plugins/reel-studio/skills/edit/references/face_review.md) ищет пересечения лиц и текста. [Автоисправление](plugins/reel-studio/skills/edit/references/visual_repair.md) может переместить простые титры или заполнить короткий пропуск в изображении и затем проверить новый экспорт. Просмотри спорные фрагменты вручную.
- [Режиссёрский разбор](plugins/reel-studio/skills/edit/references/film_director.md) оценивает динамику, композицию и эмоциональный тон по картинке и звуку. Для [фактического удержания](plugins/reel-studio/skills/edit/references/retention.md) загрузи статистику соответствующего ролика. [Локальная модель Ollama](plugins/reel-studio/skills/edit/references/film_vision.md) по запросу даёт дополнительные рекомендации по выборке кадров.
- В [галерее](https://reel-studio-codex.trafim-brokh.chatgpt.site/?lang=ru#gallery) можно воспроизвести ролики и открыть код. [Инструкция по сборке](docs/showcase.md) описывает все пять примеров и публикацию сайта. [GitHub Actions](docs/checks.md) проверяет исходники и запускает тесты для изменений в `main`.

```sh
S=plugins/reel-studio/skills/edit/scripts
python3 -B "$S/film_review.py" "edit/export/export.mp4" \
  --project "edit/project.json" --fix --out "review/first"
```

## Reel Studio 5.0

В чате редактора выбери **Диктовать** или напиши `Анимируй текст «Старт» справа с 1 с на 3 с`. Проверь время и нажми **Применить**. Для групповой правки попробуй `перемести 1,3 на 5с`. Нажми **⌘Z**, чтобы отменить действие. Для диктовки и автоматической расшифровки установи локальный Whisper по инструкции выше.

> $reel-studio:edit Собери черновик из интервью. Оставь законченные ответы в исходном порядке, исключи «реклама», заверши кадром «маяк» из папки shots. Сохрани проект и MP4, проверь результат по заданию.

### 27 возможностей версии 5

Инструкции в таблице указывают, где доступна функция и как её запустить. Последняя колонка ведёт к отдельным изменениям в GitHub.

| № | Инструкции | Что можно сделать | PR |
|---|---|---|---|
| 1 | [Голосовые правки](plugins/reel-studio/skills/edit/references/voice_chat.md) | Продиктуй команду на русском или английском через локальный Whisper. Пока идёт обработка, замени запрос и проверь предложение. | [#148](https://github.com/TrafimBrokh/reel-studio-codex/pull/148) [#154](https://github.com/TrafimBrokh/reel-studio-codex/pull/154) |
| 2 | [Центр задач](plugins/reel-studio/skills/edit/references/tool_tasks.md) · [Операции](plugins/reel-studio/skills/edit/references/task_run.md) | Запланируй проверку, субтитры или экспорт. Отвечай через уведомление, переноси и повторяй задания, пока Mac и сервер работают. | [#129](https://github.com/TrafimBrokh/reel-studio-codex/pull/129) [#168](https://github.com/TrafimBrokh/reel-studio-codex/pull/168) [#178](https://github.com/TrafimBrokh/reel-studio-codex/pull/178) |
| 3 | [Поиск в «Фото»](plugins/reel-studio/skills/edit/references/photo_search.md) | На iPhone разреши доступ к выбранным видео. Поиск проверяет предметы и текст на трёх кадрах или меньше, затем ты выбираешь файл. | [#144](https://github.com/TrafimBrokh/reel-studio-codex/pull/144) |
| 4 | [Референсы](plugins/reel-studio/skills/edit/references/reference_import.md) · [iOS](plugins/reel-studio/skills/edit/references/ios_share.md) · [Android](plugins/reel-studio/skills/edit/references/android_share.md) | Сохрани ссылку из чата или через «Поделиться». Для анализа стиля приложи своё видео. Ссылки на соцсети сохраняются как закладки. | [#119](https://github.com/TrafimBrokh/reel-studio-codex/pull/119) [#163](https://github.com/TrafimBrokh/reel-studio-codex/pull/163) [#165](https://github.com/TrafimBrokh/reel-studio-codex/pull/165) [#193](https://github.com/TrafimBrokh/reel-studio-codex/pull/193) |
| 5 | [Монтаж по голосам](plugins/reel-studio/skills/edit/references/multicam.md) | Синхронизируй камеры, сопоставь спикеров с ракурсами и проверь переключения, особенно когда говорят одновременно. | [#132](https://github.com/TrafimBrokh/reel-studio-codex/pull/132) |
| 6 | [Аккаунты и ответы](plugins/reel-studio/skills/edit/references/accounts.md) | Переключай профили, ограничивай действия и проверяй адресата и текст ответа. Токены OAuth получи отдельно. | [#177](https://github.com/TrafimBrokh/reel-studio-codex/pull/177) [#188](https://github.com/TrafimBrokh/reel-studio-codex/pull/188) |
| 7 | [Сверка с заданием](plugins/reel-studio/skills/edit/references/brief_report.md) | Сравни требования с проектом и файлом. Видны допущения, пропуски и пункты для проверки. Стоковые кадры требуют разрешения. | [#135](https://github.com/TrafimBrokh/reel-studio-codex/pull/135) [#173](https://github.com/TrafimBrokh/reel-studio-codex/pull/173) [#182](https://github.com/TrafimBrokh/reel-studio-codex/pull/182) [#198](https://github.com/TrafimBrokh/reel-studio-codex/pull/198) |
| 8 | [Чат по всему проекту](plugins/reel-studio/skills/edit/references/tool_chat.md) | Найди слова и сцены, выдели несколько клипов, обрежь или перенеси их вместе. Локальная модель может предложить до 64 действий. | [#151](https://github.com/TrafimBrokh/reel-studio-codex/pull/151) |
| 9 | [Поиск речи и действий](plugins/reel-studio/skills/edit/references/shot-actions.md) | При импорте проиндексируй речь и кадры. Найди фразу и действие в одном отрезке, добавь его на таймлайн по границам слов. | [#146](https://github.com/TrafimBrokh/reel-studio-codex/pull/146) [#164](https://github.com/TrafimBrokh/reel-studio-codex/pull/164) |
| 10 | [Черновик по смыслу](plugins/reel-studio/skills/edit/references/auto_edit.md) | Из записей или готовых SRT отбери дубли и законченные фразы в исходном порядке. Добавь перебивки и нужный финальный кадр. | [#156](https://github.com/TrafimBrokh/reel-studio-codex/pull/156) [#199](https://github.com/TrafimBrokh/reel-studio-codex/pull/199) |
| 11 | [Стиль](plugins/reel-studio/skills/edit/references/tool_references.md) · [Фрагмент](plugins/reel-studio/skills/edit/references/reference_moment.md) · [Шрифт](plugins/reel-studio/skills/edit/references/title_style.md) | Выбери момент или диапазон и перенеси примерный вид титра или перехода. Длина проекта сохранится. | [#122](https://github.com/TrafimBrokh/reel-studio-codex/pull/122) [#143](https://github.com/TrafimBrokh/reel-studio-codex/pull/143) [#158](https://github.com/TrafimBrokh/reel-studio-codex/pull/158) [#179](https://github.com/TrafimBrokh/reel-studio-codex/pull/179) |
| 12 | [Стиль канала](plugins/reel-studio/skills/edit/references/profiles.md) | Сохраняй любимых авторов и оформление отдельно для каждого канала. Обучение при сохранении включается вручную. | [#142](https://github.com/TrafimBrokh/reel-studio-codex/pull/142) [#157](https://github.com/TrafimBrokh/reel-studio-codex/pull/157) |
| 13 | [Анимация из чата](plugins/reel-studio/skills/edit/references/motion_chat.md) | Добавь титр и логотип. Меняй текст, время, цвет и траекторию следующей командой. Слои остаются редактируемыми. | [#152](https://github.com/TrafimBrokh/reel-studio-codex/pull/152) |
| 14 | [Редактор слов](plugins/reel-studio/skills/edit/references/word-editor.md) | Меняй текст и время отдельных слов, дели фразы, проверяй подсветку и загружай свои шрифты TTF или OTF. | [#125](https://github.com/TrafimBrokh/reel-studio-codex/pull/125) [#150](https://github.com/TrafimBrokh/reel-studio-codex/pull/150) [#169](https://github.com/TrafimBrokh/reel-studio-codex/pull/169) |
| 15 | [Монтаж по музыке](plugins/reel-studio/skills/edit/references/beats.md) | Задай частоту склеек для куплета и припева, сохрани речь и заверши на последнем акценте. Проверь найденные границы. | [#180](https://github.com/TrafimBrokh/reel-studio-codex/pull/180) |
| 16 | [Кривая скорости](plugins/reel-studio/skills/edit/references/speedcurve.md) · [Рендер](plugins/reel-studio/skills/edit/references/ramp.md) | Меняй скорость от 0,25× до 20×, ставь стоп-кадры и возвращайся к точкам кривой. Сохраняй оригинал. | [#137](https://github.com/TrafimBrokh/reel-studio-codex/pull/137) [#185](https://github.com/TrafimBrokh/reel-studio-codex/pull/185) |
| 17 | [Прокси для просмотра](plugins/reel-studio/skills/edit/references/studio.md) | Для больших видео редактор готовит копии до 720p. Можно вернуться к оригиналам. Для экспорта используются исходники. | [#170](https://github.com/TrafimBrokh/reel-studio-codex/pull/170) |
| 18 | [Цвет и фактура](plugins/reel-studio/skills/edit/references/grade.md) | Загрузи таблицу цвета .cube, проверь кадр, настрой зерно, виньетку и искажение. Сохрани рецепт для повторной правки. | [#145](https://github.com/TrafimBrokh/reel-studio-codex/pull/145) [#161](https://github.com/TrafimBrokh/reel-studio-codex/pull/161) |
| 19 | [iPhone](plugins/reel-studio/skills/edit/references/ios.md) · [Android](plugins/reel-studio/skills/edit/references/android.md) · [Веб](plugins/reel-studio/skills/edit/references/mobile.md) | Нативные проекты поддерживают монтаж и экспорт MP4. На iPhone есть запись голоса и автосубтитры. Веб-версия хранит несколько черновиков и умеет отправлять задания на твой Mac. | [#121](https://github.com/TrafimBrokh/reel-studio-codex/pull/121) [#124](https://github.com/TrafimBrokh/reel-studio-codex/pull/124) [#131](https://github.com/TrafimBrokh/reel-studio-codex/pull/131) [#134](https://github.com/TrafimBrokh/reel-studio-codex/pull/134) [#140](https://github.com/TrafimBrokh/reel-studio-codex/pull/140) [#153](https://github.com/TrafimBrokh/reel-studio-codex/pull/153) [#160](https://github.com/TrafimBrokh/reel-studio-codex/pull/160) [#166](https://github.com/TrafimBrokh/reel-studio-codex/pull/166) [#175](https://github.com/TrafimBrokh/reel-studio-codex/pull/175) [#176](https://github.com/TrafimBrokh/reel-studio-codex/pull/176) [#184](https://github.com/TrafimBrokh/reel-studio-codex/pull/184) [#189](https://github.com/TrafimBrokh/reel-studio-codex/pull/189) |
| 20 | [Перенос](plugins/reel-studio/skills/edit/references/mobile_handoff.md) · [Синхронизация](plugins/reel-studio/skills/edit/references/project_sync.md) | Переноси совместимые веб-проекты с медиа в .reelpack. Между Mac используй версии и проверку конфликтов в своей синхронизируемой папке. | [#155](https://github.com/TrafimBrokh/reel-studio-codex/pull/155) [#186](https://github.com/TrafimBrokh/reel-studio-codex/pull/186) [#195](https://github.com/TrafimBrokh/reel-studio-codex/pull/195) |
| 21 | [Лента по теме](plugins/reel-studio/skills/edit/references/trends.md) · [PeerTube](plugins/reel-studio/skills/edit/references/peertube.md) | Начни с локальных подсказок. По запросу добавь открытые источники или свою выборку Reels. У каждого показателя есть источник. | [#181](https://github.com/TrafimBrokh/reel-studio-codex/pull/181) [#191](https://github.com/TrafimBrokh/reel-studio-codex/pull/191) |
| 22 | [Идеи из статистики](plugins/reel-studio/skills/edit/references/account_ideas.md) · [YouTube](plugins/reel-studio/skills/edit/references/youtube_stats.md) | Получи три идеи по сильным публикациям из выгрузки или доступного Instagram. Для своего YouTube добавь время просмотра. | [#147](https://github.com/TrafimBrokh/reel-studio-codex/pull/147) [#183](https://github.com/TrafimBrokh/reel-studio-codex/pull/183) |
| 23 | [Контент-план](plugins/reel-studio/skills/edit/references/content_plan.md) | Составь план на неделю по одной теме. Добавь примеры и сравнение с похожими аккаунтами из своих данных. Для ссылки нужен свой хостинг. | [#139](https://github.com/TrafimBrokh/reel-studio-codex/pull/139) [#172](https://github.com/TrafimBrokh/reel-studio-codex/pull/172) [#187](https://github.com/TrafimBrokh/reel-studio-codex/pull/187) |
| 24 | [Варианты в Video API](plugins/reel-studio/skills/edit/references/video_api.md) | Задай до пяти референсов для примерного подбора цвета и до 20 версий с разным монтажом, оформлением или размером. | [#130](https://github.com/TrafimBrokh/reel-studio-codex/pull/130) [#190](https://github.com/TrafimBrokh/reel-studio-codex/pull/190) |
| 25 | [Пакетные правки](plugins/reel-studio/skills/edit/references/revise_project.md) · [Экспорт](plugins/reel-studio/skills/edit/references/video_api.md) | Измени несколько версий по ID, добавь медиа и экспортируй заново. Предыдущие версии сохраняются. | [#127](https://github.com/TrafimBrokh/reel-studio-codex/pull/127) [#136](https://github.com/TrafimBrokh/reel-studio-codex/pull/136) [#141](https://github.com/TrafimBrokh/reel-studio-codex/pull/141) [#192](https://github.com/TrafimBrokh/reel-studio-codex/pull/192) [#194](https://github.com/TrafimBrokh/reel-studio-codex/pull/194) |
| 26 | [Большие файлы](plugins/reel-studio/skills/edit/references/multipart_upload.md) · [Импорт](plugins/reel-studio/skills/edit/references/stream_import.md) | Передай до 200 исходников, до трёх часов видео суммарно и до 10 ГиБ на файл при загрузке частями. Доступен импорт по HTTPS и из Google Drive. Результат до 30 минут. | [#123](https://github.com/TrafimBrokh/reel-studio-codex/pull/123) [#128](https://github.com/TrafimBrokh/reel-studio-codex/pull/128) [#138](https://github.com/TrafimBrokh/reel-studio-codex/pull/138) [#149](https://github.com/TrafimBrokh/reel-studio-codex/pull/149) [#159](https://github.com/TrafimBrokh/reel-studio-codex/pull/159) [#162](https://github.com/TrafimBrokh/reel-studio-codex/pull/162) |
| 27 | [Повторы](plugins/reel-studio/skills/edit/references/api_ops.md) · [Вебхуки](plugins/reel-studio/skills/edit/references/api_notifications.md) · [Лимит](plugins/reel-studio/skills/edit/references/api_budget.md) | В активной сессии ключ запроса действует до 24 часов. Для вебхука предусмотрено до 12 попыток. Локальный лимит расходов по умолчанию равен нулю. | [#120](https://github.com/TrafimBrokh/reel-studio-codex/pull/120) [#126](https://github.com/TrafimBrokh/reel-studio-codex/pull/126) [#133](https://github.com/TrafimBrokh/reel-studio-codex/pull/133) [#167](https://github.com/TrafimBrokh/reel-studio-codex/pull/167) [#171](https://github.com/TrafimBrokh/reel-studio-codex/pull/171) [#174](https://github.com/TrafimBrokh/reel-studio-codex/pull/174) |

### Что требует настройки

- **Локальный редактор.** Встроенные команды работают по русским и английским шаблонам. Для свободного диалога можно подключить локальную модель Ollama. Проверяй распознавание слов, спикеров, действий и стиля на исходном материале.
- **Телефон.** В репозитории есть [проект Xcode](native/ios), [проект Android Studio](native/android) и [веб-приложение](mobile). Нативные приложения нужно собрать. Функции отличаются, например автоматическая расшифровка доступна на iPhone и через собственный сервер веб-приложения. Нативные черновики хранятся на устройстве.
- **Сервисы.** Синхронизация, обработка на другом Mac и публичная ссылка на план требуют твоей инфраструктуры. Лента использует локальные идеи и выбранные источники. Примеры из Instagram и TikTok для сравнения нужно предоставить. Встроенной платной генерации нет.

## Reel Studio 4.0

В [меню инструментов](plugins/reel-studio/skills/edit/references/studio.md) **⌥T** выбери команду для монтажа, графики, звука или экспорта. Чтобы попробовать чат, выбери клип, нажми **Чат** и напиши «Приблизь на 20%». Проверь предложение и нажми **Применить**. Отменить можно через **⌘Z**. Для экспорта одного отрезка отметь границы клавишами **I** и **O** и выбери **Инструменты → Проект → Экспорт с настройками**. Обычная кнопка **Экспорт** сохранит весь ролик.

> $reel-studio:edit Сократи интервью до минуты, сохрани законченные ответы и подбери перебивки из папки shots по смыслу речи. Выдели основные слова в субтитрах, проверь, что они не закрывают лица, и открой проект.

Короткие команды чата и монтаж по описанию работают по локальным правилам. Для свободных формулировок и анализа кадра можно подключить свою модель Ollama. Сервисы требуют собственных ключей и прав доступа. Перед отправкой данных проверь получателя и возможные расходы.

### 28 возможностей версии 4

Ссылки в таблице ведут на инструкции с примерами и на изменения в GitHub. Часть функций запускается через Codex или Терминал.

| № | Инструкция | Что можно сделать | PR |
| --- | --- | --- | --- |
| 1 | [Описание сцен](plugins/reel-studio/skills/edit/references/describe.md) | После импорта видео получишь короткие описания на английском. Проверь их по кадрам. | [#95](https://github.com/TrafimBrokh/reel-studio-codex/pull/95) [#106](https://github.com/TrafimBrokh/reel-studio-codex/pull/106) |
| 2 | [Перебивки по речи](plugins/reel-studio/skills/edit/references/broll.md) | Подбери кадры к фразам из SRT через CLIP или ключевые слова. Голос останется на основной дорожке. | [#79](https://github.com/TrafimBrokh/reel-studio-codex/pull/79) |
| 3 | [Отбор дублей](plugins/reel-studio/skills/edit/references/takes.md) | Сравни речь, звук, резкость, движение и поворот головы. Направление взгляда оценивается приблизительно. | [#80](https://github.com/TrafimBrokh/reel-studio-codex/pull/80) |
| 4 | [Сокращение записи](plugins/reel-studio/skills/edit/references/highlights.md) | Выбери фрагменты расшифровки под нужную длительность. Проверь, сохранился ли смысл цитат. | [#81](https://github.com/TrafimBrokh/reel-studio-codex/pull/81) |
| 5 | [Стиль канала](plugins/reel-studio/skills/edit/references/style_memory.md) | Сохрани параметры одобренных проектов в локальном профиле и примени к новому ролику. | [#75](https://github.com/TrafimBrokh/reel-studio-codex/pull/75) |
| 6 | [Несколько референсов](plugins/reel-studio/skills/edit/references/stylematch.md) | Задай отдельные веса для темпа, цвета, титров и звука. Первый референс задаёт длину. | [#82](https://github.com/TrafimBrokh/reel-studio-codex/pull/82) |
| 7 | [Варианты монтажа](plugins/reel-studio/skills/edit/references/variations.md) | Собери до 20 вариантов с разным порядком сцен, хронометражем и кадрированием. Проверь склейки речи. | [#85](https://github.com/TrafimBrokh/reel-studio-codex/pull/85) |
| 8 | [Правки по скриншоту](plugins/reel-studio/skills/edit/references/markup.md) | Обведи одну область на кадре, чтобы размыть её, добавить или переместить титр. | [#96](https://github.com/TrafimBrokh/reel-studio-codex/pull/96) |
| 9 | [Чат редактора](plugins/reel-studio/skills/edit/references/tool_chat.md) | Проверь правку с учётом клипа, выделения и курсора. Кадр можно передать локальной модели с поддержкой изображений. | [#101](https://github.com/TrafimBrokh/reel-studio-codex/pull/101) [#102](https://github.com/TrafimBrokh/reel-studio-codex/pull/102) |
| 10 | [Монтаж со сдвигом](plugins/reel-studio/skills/edit/references/ripple.md) | Вставь паузу или удали отрезок со сдвигом незаблокированных дорожек. | [#78](https://github.com/TrafimBrokh/reel-studio-codex/pull/78) |
| 11 | [Маска объекта](plugins/reel-studio/skills/edit/references/smart_mask.md) | Выбери объект для отслеживания контура с Apple Vision. Проверь кадры, где его перекрывают. | [#87](https://github.com/TrafimBrokh/reel-studio-codex/pull/87) |
| 12 | [Ключевые кадры](plugins/reel-studio/skills/edit/references/automation.md) | Меняй громкость, силу эффекта, насыщенность, контраст и яркость независимо друг от друга. | [#89](https://github.com/TrafimBrokh/reel-studio-codex/pull/89) |
| 13 | [Раскладки](plugins/reel-studio/skills/edit/references/layouts.md) | Замени клипы в ячейках десяти макетов, включая сетку, разделённый экран и картинку в картинке. | [#83](https://github.com/TrafimBrokh/reel-studio-codex/pull/83) |
| 14 | [Векторные слои](plugins/reel-studio/skills/edit/references/vectors.md) | Редактируй фигуры, кривые Безье, обводку и заливку. | [#90](https://github.com/TrafimBrokh/reel-studio-codex/pull/90) |
| 15 | [Экспорт отрезка](plugins/reel-studio/skills/edit/references/export-range.md) | Сохрани видео и субтитры в границах выделения. В JSON останется весь проект. | [#76](https://github.com/TrafimBrokh/reel-studio-codex/pull/76) |
| 16 | [Настройки экспорта](plugins/reel-studio/skills/edit/references/export-settings.md) | Настрой битрейт, оцени размер файла или выбери один из шести профилей экспорта. | [#93](https://github.com/TrafimBrokh/reel-studio-codex/pull/93) |
| 17 | [Пресеты движения](plugins/reel-studio/skills/edit/references/motion.md) | Сохрани анимацию клипа в редакторе или шаблон Remotion с кодом и параметрами через Терминал. | [#88](https://github.com/TrafimBrokh/reel-studio-codex/pull/88) |
| 18 | [Позиция субтитров](plugins/reel-studio/skills/edit/references/caption_position.md) | Смести пословные субтитры, чтобы они меньше перекрывали найденные лица. | [#77](https://github.com/TrafimBrokh/reel-studio-codex/pull/77) |
| 19 | [Акценты в субтитрах](plugins/reel-studio/skills/edit/references/caption_emphasis.md) | Выдели слова цветом и анимацией размера. Задай слова вручную или доверь выбор алгоритму. | [#91](https://github.com/TrafimBrokh/reel-studio-codex/pull/91) |
| 20 | [Запись голоса](plugins/reel-studio/skills/edit/references/record.md) | Разреши доступ к микрофону, прослушай дубль и вставь его в точке курсора. | [#86](https://github.com/TrafimBrokh/reel-studio-codex/pull/86) |
| 21 | [Обработка звука](plugins/reel-studio/skills/edit/references/audiofx.md) | Сравни оригинал со звуком после эквалайзера, фильтров, компрессии, реверберации и эха. | [#94](https://github.com/TrafimBrokh/reel-studio-codex/pull/94) |
| 22 | [Эффекты Freesound](plugins/reel-studio/skills/edit/references/freesound.md) | Найди короткие шумовые эффекты CC0 со своим API-ключом. Перед импортом проверь лицензию. | [#97](https://github.com/TrafimBrokh/reel-studio-codex/pull/97) |
| 23 | [Общая медиатека](plugins/reel-studio/skills/edit/references/media_library.md) | Храни по одной копии каждого файла и восстанавливай ссылки в проектах. Подойдёт своя папка или синхронизация с Dropbox. | [#98](https://github.com/TrafimBrokh/reel-studio-codex/pull/98) |
| 24 | [Монтаж на телефоне](plugins/reel-studio/skills/edit/references/mobile.md) | Сними и обрежь видео, добавь титры и звук, сохрани ролик на устройстве. Экспорт идёт в реальном времени. | [#103](https://github.com/TrafimBrokh/reel-studio-codex/pull/103) |
| 25 | [Личные рекомендации](plugins/reel-studio/skills/edit/references/trends.md) | Загрузи доступную тебе статистику Reels и оцени идеи для персонального рейтинга. Изначально база пустая. | [#100](https://github.com/TrafimBrokh/reel-studio-codex/pull/100) |
| 26 | [План на неделю](plugins/reel-studio/skills/edit/references/content_plan.md) | Подготовь семь черновиков сценариев по странице продукта и календарь ICS. Проверь характеристики товара. | [#99](https://github.com/TrafimBrokh/reel-studio-codex/pull/99) |
| 27 | [Notion](plugins/reel-studio/skills/edit/references/notion.md) / [Instagram Direct](plugins/reel-studio/skills/edit/references/ig_direct.md) | Прочитай бриф, сохрани одобренный план или подтверди ответ на входящее сообщение за последние 24 часа. | [#92](https://github.com/TrafimBrokh/reel-studio-codex/pull/92) [#84](https://github.com/TrafimBrokh/reel-studio-codex/pull/84) |
| 28 | [Монтаж по описанию](plugins/reel-studio/skills/edit/references/director.md) / [Video API](plugins/reel-studio/skills/edit/references/video_api.md) | Передай исходники и задачу локальному сервису, внеси правки и скачай видео и проект JSON. | [#104](https://github.com/TrafimBrokh/reel-studio-codex/pull/104) [#105](https://github.com/TrafimBrokh/reel-studio-codex/pull/105) |

## Другие сценарии монтажа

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

- [Мобильное веб-приложение](plugins/reel-studio/skills/edit/references/mobile.md) сохраняет черновики и экспортирует ролики в 720p или 1080p. Браузер выбирает доступный формат MP4 или WebM. Для установки размести содержимое `mobile/` на своём HTTPS-сайте. Чтобы продолжить монтаж на Mac, перенеси JSON и исходники.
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
