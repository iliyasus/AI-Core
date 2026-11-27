#Задача 2 (легкая)
#Функция считает гласные буквы в тексте (руские и английские)
#Большие и малегькие 
#Пример: count_vowels("Apple") -> 2

def count_vowels(text):
    vowels = set("aeiouAEIOUаеёиоуыэюяАЕЁИОУЫЭЮЯ")
    return sum(1 for char in text if char in vowels)

def check(name, got, expected):
     status = "Ok" if got == expected else "fail"
     print(f"{status} {name}: получили {got!r}, ожидали {expected!r}")

if __name__ == "__main__":
    check("hello", count_vowels("hello"), 2)
    check("Apple", count_vowels("Apple"), 2)
    check("Алматы", count_vowels("Алматы"), 3)
    check("ОКНО", count_vowels("ОКНО"), 2)
    check("пусто", count_vowels(""), 0)