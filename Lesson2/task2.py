import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass


def normalize(text):
    text = text.lower()
    text = text.replace(",", "").replace(".", "").replace("!", "").replace("?", "")
    return " ".join(text.split())


def check_contradictions(texts):
    contradictions = []

    opposite_rules = [
        (
            "python является интерпретируемым языком",
            "python не является интерпретируемым языком",
        ),
    ]

    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            text1 = normalize(texts[i])
            text2 = normalize(texts[j])

            for left_rule, right_rule in opposite_rules:
                left_match = left_rule in text1
                right_match = right_rule in text2
                reverse_left = right_rule in text1
                reverse_right = left_rule in text2

                if (left_match and right_match) or (reverse_left and reverse_right):
                    contradictions.append((texts[i], texts[j]))

    return contradictions


ai_responses = [
    "Python является интерпретируемым языком",
    "Python не является интерпретируемым языком",
    "HTML используется для создания структуры веб-страниц",
    "HTML является языком программирования",
    "SQL используется для работы с базами данных",
]

contradictions = check_contradictions(ai_responses)

if contradictions:
    print("Найдены возможные противоречия:\n")
    for index, (first, second) in enumerate(contradictions, 1):
        print(f"Пара {index}:")
        print(f"1. {first}")
        print(f"2. {second}")
        print("\nСтатус: Требуется проверка")
else:
    print("Противоречий не найдено.")
