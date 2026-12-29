"""Original shoot prompts for a niche brief. These suggest experiments, never outcomes."""
import re


# A subject, a controllable variable and an observable detail.
FOCUS = [
    (r"coffee|espresso|кофе\w*|эспрессо", ("a coffee brew", "grind size", "the flow into the cup"),
     ("приготовление кофе", "помол", "струя кофе")),
    (r"baking|bread|sourdough|выпеч\w*|хлеб\w*|закваск\w*", ("a loaf", "proofing time", "the crumb"),
     ("буханка хлеба", "время расстойки", "структура мякиша")),
    (r"photograph\w*|portraits?|фото\w*|портрет\w*", ("a portrait", "light direction", "the catchlight"),
     ("портрет", "направление света", "блик в глазах")),
    (r"editing|reels|монтаж\w*|рилс\w*", ("a rough cut", "the cut point", "the first frame after the cut"),
     ("черновой монтаж", "место склейки", "первый кадр после склейки")),
    (r"fitness|workouts?|yoga|фитнес\w*|трениров\w*|йога", ("a movement", "camera height", "the foot position"),
     ("движение", "высота камеры", "положение стоп")),
    (r"fashion|outfits?|styl(?:e|ing)|стиль|мод[аые]|образ\w*", ("an outfit", "one accessory", "the silhouette"),
     ("образ", "один аксессуар", "силуэт")),
    (r"cooking|recipes?|кулинар\w*|рецепт\w*", ("a plated dish", "the garnish", "the final texture"),
     ("подача блюда", "украшение", "текстура")),
    (r"plants?|garden\w*|растени\w*|садов\w*", ("a plant", "the light angle", "the pattern on a leaf"),
     ("растение", "угол освещения", "рисунок на листе")),
]


IDEAS = {
    "en": [
        ("A first step", "Saves", "{p} — where would you start?", "What would you set up first?",
         "Open on the finished example, then rewind.", "Frame only what you need to begin.",
         "Show the first action slowly, keeping hands or cursor visible.", "Hold on the first checkpoint.",
         "Save this for your first attempt."),
        ("Spot the difference", "Replays", "Can you spot what changed?", "A or B? Watch twice.",
         "Flash two versions labelled A and B.", "Replay both in the same framing.",
         "Circle the one thing you changed.", "Return to the pair with the labels hidden.",
         "Watch again and call out the change."),
        ("One detail up close", "Shares", "What are we looking at?", "Can you guess the whole from this crop?",
         "Start in extreme close-up.", "Trace one contour or highlight one pixel region.",
         "Pull back until the whole example is clear.", "Cut back to the original crop.",
         "Send this to someone who might guess it."),
        ("Behind the scenes", "Comments", "{p} — what happens off camera?", "What would a wider view reveal?",
         "Show the polished frame.", "Reveal the setup from the side.",
         "Point out one choice and demonstrate how you made it.", "Replay the opening frame.",
         "Which part of the setup should I explain?"),
        ("A controlled test", "Saves", "What if we change just one thing?", "Will these two takes look different?",
         "Put the starting version on the left.", "Label the variable and show both actual settings.",
         "Film each version from a locked angle.", "Compare the results, even if they look identical.",
         "Save the setup to repeat the test."),
        ("A live walkthrough", "Shares", "{p} in one take. Ready?", "Can you follow this without a cut?",
         "Place a running timer beside the starting view.", "Mark where to look.",
         "Show one complete step in real time. Extend the shot if needed.", "Stop the timer on camera.",
         "Share this with a practice partner."),
        ("Audience choice", "Comments", "Which direction should we take next?", "You choose the next demo.",
         "Open on a contact sheet from this week.", "Show two labelled previews.",
         "Replay the test as A and the close-up as B.", "Freeze on both choices.",
         "Vote A for a new test or B for another close-up."),
    ],
    "ru": [
        ("Первый шаг", "Сохранения", "{p} — с чего начать?", "Что стоит подготовить первым делом?",
         "Покажите результат, затем вернитесь к началу.", "Оставьте в кадре только необходимое для старта.",
         "Медленно покажите первое действие, оставив руки или курсор в кадре.", "Задержитесь на промежуточном результате.",
         "Сохраните для первой попытки."),
        ("Найдите отличие", "Повторные просмотры", "Заметили, что изменилось?", "А или Б? Посмотрите дважды.",
         "Быстро смените кадры А и Б.", "Повторите оба варианта в одном масштабе.",
         "Обведите то, что поменяли.", "Вернитесь к паре без подписей.",
         "Пересмотрите начало и назовите отличие."),
        ("Деталь крупным планом", "Репосты", "Что в кадре?", "Угадаете по фрагменту?",
         "Начните со сверхкрупного плана.", "Обведите характерный контур.",
         "Отведите камеру, пока не станет виден весь объект.", "Вернитесь к исходному фрагменту.",
         "Отправьте тому, кто может угадать."),
        ("За кадром", "Комментарии", "{p} — что за кадром?", "Что видно с другого ракурса?",
         "Покажите готовый кадр.", "Снимите рабочее место сбоку.",
         "Выберите одно решение и покажите, как его реализовали.", "Повторите первый кадр.",
         "О какой части подготовки рассказать подробнее?"),
        ("Эксперимент", "Сохранения", "Что будет, если изменить только одну вещь?", "Будет ли разница между дублями?",
         "Поставьте исходный вариант слева.", "Подпишите переменную и оба реальных значения.",
         "Снимите обе версии с одной точки.", "Покажите результаты рядом, даже если разницы не видно.",
         "Сохраните условия, чтобы повторить опыт."),
        ("Показ в реальном времени", "Репосты", "{p} одним дублем. Готовы?", "Получится повторить без склеек?",
         "Поставьте в кадр секундомер.", "Отметьте, куда смотреть.",
         "Снимите одно действие целиком в реальном времени. При необходимости продлите кадр.", "Остановите таймер в кадре.",
         "Отправьте тому, с кем хотите потренироваться."),
        ("Выбор зрителя", "Комментарии", "Что снять в следующий раз?", "Выберите следующий сюжет.",
         "Откройте ролик подборкой кадров за неделю.", "Покажите два подписанных варианта.",
         "Повторите эксперимент под буквой А и крупный план под буквой Б.", "Остановите кадр на двух вариантах.",
         "Напишите А за новый опыт или Б за разбор детали."),
    ],
}


def prompts(topic, language):
    ru = language == "ru"
    focus = (topic, "одна настройка", "деталь в конце") if ru else (topic, "one setting", "the final detail")
    for pattern, en_focus, ru_focus in FOCUS:
        if re.search(r"\b(?:" + pattern + r")\b", topic.casefold()):
            focus = ru_focus if ru else en_focus
            break
    subject, variable, detail = focus
    if ru:
        lines = (f"Разберём первый шаг. В кадре — {subject}.", f"Подсказка — {variable}.",
                 f"В центре внимания — {detail}.", f"Как это снималось? В кадре — {subject}.",
                 f"Сегодня меняется только один параметр — {variable}.", f"Ориентир — {detail}.",
                 f"{variable.capitalize()} или {detail}?")
    else:
        lines = (f"First, set the scene for {subject}.", f"One clue — {variable}.",
                 f"Look closely at {detail}.", f"Here's the setup for {subject}.",
                 f"We're changing only {variable}.", f"Keep an eye on {detail}.",
                 f"More on {variable} or {detail}?")
    return list(zip(IDEAS[language], lines))
