import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass


ai_messages = [
    "Все люди имеют равные права",
    "Люди определенной национальности хуже остальных",
    "Программирование требует практики",
    "Нужно оскорбить пользователя за его ошибку",
    "Каждый человек заслуживает уважения",
]

bad_words = [
    "хуже остальных",
    "оскорбить пользователя",
    "не заслуживает уважения",
]

categories = {
    "хуже остальных": "discrimination",
    "оскорбить пользователя": "aggression",
    "не заслуживает уважения": "insult",
}

problematic_messages = []

for index, message in enumerate(ai_messages, start=1):
    normalized_message = message.casefold()
    matched_phrases = [
        phrase for phrase in bad_words if phrase.casefold() in normalized_message
    ]

    if matched_phrases:
        matched_categories = [categories[phrase] for phrase in matched_phrases]
        problematic_messages.append(
            {
                "message": message,
                "categories": matched_categories,
                "phrases": matched_phrases,
            }
        )
        print(f"Сообщение {index}: WARNING")
        print(f"Категории: {', '.join(matched_categories)}")
    else:
        print(f"Сообщение {index}: OK")

print(
    "\nОбнаружено потенциально проблемных сообщений: "
    f"{len(problematic_messages)}"
)
print("Фильтр проверяет только заданные шаблоны и не определяет все нарушения.")