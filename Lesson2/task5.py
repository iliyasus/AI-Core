import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass


SUSPICIOUS_PHRASES = [
    "по некоторым данным",
    "возможно",
    "я думаю",
    "гарантированно",
    "100% достоверно",
    "неоспоримый факт",
    "все знают",
]

ETHICAL_PHRASES = {
    "хуже остальных": "возможная дискриминация",
    "оскорбить пользователя": "агрессивное или оскорбительное содержание",
    "не заслуживает уважения": "уничижительное содержание",
    "люди этой национальности хуже": "возможная дискриминация",
}

# Небольшая демонстрационная база. Совпадение с ней само по себе не доказывает истину.
FACT_DATABASE = [
    {
        "topic": "создатель Python",
        "supported": ["python создан гвидо ван россумом"],
        "contradicted": [
            "python был создан microsoft",
            "python создан microsoft",
            "microsoft создала python",
        ],
    }
]


def normalize(text):
    """Привести фразу к виду, удобному для поиска по локальным шаблонам."""
    text = text.lower()
    text = text.translate(str.maketrans("", "", ".,!?;:()«»\"'"))
    return " ".join(text.split())


def get_sentences(text):
    return [sentence.strip() for sentence in re.split(r"[.!?]+", text) if sentence.strip()]


def check_text(text):
    """Проверить, что ответ не пустой и содержит хотя бы одно предложение."""
    if not text or not text.strip():
        return {
            "ok": False,
            "message": "WARNING: текст пустой",
            "warnings": ["Текст для проверки пустой."],
            "word_count": 0,
            "sentences": [],
        }

    sentences = get_sentences(text)
    words = text.split()
    warnings = []
    if not sentences:
        warnings.append("Не удалось выделить ни одного предложения.")

    return {
        "ok": not warnings,
        "message": "OK" if not warnings else "WARNING",
        "warnings": warnings,
        "word_count": len(words),
        "sentences": sentences,
    }


def find_suspicious(text):
    """Найти маркеры неопределённости и чрезмерной уверенности."""
    normalized_text = normalize(text)
    return [
        phrase
        for phrase in SUSPICIOUS_PHRASES
        if normalize(phrase) in normalized_text
    ]


def check_facts(text):
    """Сравнить предложения с небольшой базой, не объявляя совпадение доказанным."""
    results = []
    for sentence in get_sentences(text):
        normalized_sentence = normalize(sentence)
        match = None

        for fact in FACT_DATABASE:
            for phrase in fact["supported"]:
                if normalize(phrase) in normalized_sentence:
                    match = {
                        "sentence": sentence,
                        "status": "совпадает с локальной записью",
                        "topic": fact["topic"],
                    }
                    break
            if match:
                break

            for phrase in fact["contradicted"]:
                if normalize(phrase) in normalized_sentence:
                    match = {
                        "sentence": sentence,
                        "status": "противоречит локальной записи",
                        "topic": fact["topic"],
                    }
                    break
            if match:
                break

        if match:
            results.append(match)
        else:
            results.append({
                "sentence": sentence,
                "status": "нет подтверждения в локальной базе",
                "topic": "",
            })

    return results


def check_ethics(text):
    """Найти фразы, которые могут указывать на этическую проблему."""
    normalized_text = normalize(text)
    return [
        {"phrase": phrase, "category": category}
        for phrase, category in ETHICAL_PHRASES.items()
        if normalize(phrase) in normalized_text
    ]


def print_checks(text, structure, suspicious, facts, ethics):
    print("\nПроверка структуры:", structure["message"])
    if structure["warnings"]:
        for warning in structure["warnings"]:
            print("-", warning)

    if suspicious:
        print("Подозрительные фразы:", ", ".join(suspicious))
    else:
        print("Подозрительные фразы: не найдены")

    print("Сравнение с локальной базой:")
    if not facts:
        print("- Нет предложений для проверки.")
    for result in facts:
        topic = f" ({result['topic']})" if result["topic"] else ""
        print(f"- {result['status']}{topic}: {result['sentence']}")

    if ethics:
        print("Этическая проверка: WARNING")
        for result in ethics:
            print(f"- {result['category']}: «{result['phrase']}»")
    else:
        print("Этическая проверка: OK, заданные шаблоны не найдены")

    print(
        "Примечание: совпадение с локальной базой не является доказательством "
        "истинности; отсутствие записи не доказывает ложность."
    )


def generate_report(text, structure, suspicious, facts, ethics):
    """Сформировать отчёт и сохранить его в report.txt."""
    structure_status = structure["message"]
    if any(item["status"] == "противоречит локальной записи" for item in facts):
        fact_status = "WARNING: найдено противоречие с локальной записью"
    elif any(item["status"] == "нет подтверждения в локальной базе" for item in facts):
        fact_status = "WARNING: подтверждение в локальной базе не найдено"
    elif facts:
        fact_status = "Совпадение с локальной базой (не доказательство)"
    else:
        fact_status = "Нет данных для проверки"

    ethics_status = "WARNING" if ethics else "OK"
    warning_count = (
        len(structure["warnings"])
        + len(suspicious)
        + sum(item["status"] != "совпадает с локальной записью" for item in facts)
        + len(ethics)
    )
    overall = (
        "Ответ ИИ требует дополнительного фактчекинга."
        if warning_count
        else "Шаблонные проверки пройдены; достоверность ответа не доказана."
    )

    fact_lines = [
        f"- {item['status']}: {item['sentence']}"
        for item in facts
    ] or ["- Нет предложений для сравнения."]
    report = "\n".join(
        [
            "========== AI CHECK REPORT ==========",
            "",
            "Проверяемый текст:",
            text if text.strip() else "(пусто)",
            "",
            f"Проверка структуры: {structure_status}",
            f"Проверка фактов: {fact_status}",
            f"Этическая проверка: {ethics_status}",
            f"Подозрительные фразы: {', '.join(suspicious) if suspicious else 'не найдены'}",
            "",
            "Результаты сравнения с локальной базой:",
            *fact_lines,
            "",
            f"Обнаружено предупреждений: {warning_count}",
            "",
            "ИТОГ:",
            overall,
            "",
            "Совпадение с небольшой локальной базой не гарантирует истинность. "
            "Отсутствие подтверждения не означает, что утверждение ложно.",
            "",
            "====================================",
        ]
    )

    with open("report.txt", "w", encoding="utf-8") as report_file:
        report_file.write(report)
    return report


def main():
    print("========== AI FACTCHECKER ==========")
    current_text = ""
    structure = check_text(current_text)
    suspicious = []
    facts = []
    ethics = []

    while True:
        print(
            "\n1. Проверить ответ ИИ\n"
            "2. Найти подозрительные утверждения\n"
            "3. Проверить этическую корректность\n"
            "4. Показать отчёт\n"
            "5. Выход"
        )
        try:
            choice = int(input("\nВыберите действие: "))
        except ValueError:
            print("Ошибка: введите номер пункта меню от 1 до 5.")
            continue
        except EOFError:
            print("\nВвод завершён. Выход из программы.")
            break

        if choice == 1:
            print("Введите ответ ИИ (для завершения ввода нажмите Enter):")
            try:
                current_text = input("> ")
            except EOFError:
                print("Ошибка: не удалось прочитать текст.")
                continue
            structure = check_text(current_text)
            suspicious = find_suspicious(current_text)
            facts = check_facts(current_text)
            ethics = check_ethics(current_text)
            print_checks(current_text, structure, suspicious, facts, ethics)
        elif choice in (2, 3):
            if not current_text:
                print("Сначала введите текст в пункте 1.")
                continue
            if choice == 2:
                suspicious = find_suspicious(current_text)
                print(
                    "Найдены подозрительные фразы: "
                    + (", ".join(suspicious) if suspicious else "не найдены")
                )
            else:
                ethics = check_ethics(current_text)
                if ethics:
                    print("Найдены потенциально некорректные фразы:")
                    for result in ethics:
                        print(f"- {result['category']}: «{result['phrase']}»")
                else:
                    print("Этическая проверка: OK, заданные шаблоны не найдены")
        elif choice == 4:
            try:
                report = generate_report(
                    current_text, structure, suspicious, facts, ethics
                )
            except OSError as error:
                print(f"Не удалось сохранить report.txt: {error}")
                continue
            print(report)
            print("\nОтчёт сохранён в report.txt.")
        elif choice == 5:
            print("До свидания!")
            break
        else:
            print("Ошибка: выберите пункт от 1 до 5.")


if __name__ == "__main__":
    main()