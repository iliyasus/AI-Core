#Задача 1 (легкая)
#Фукция проверяет, отсортирован ли список по возрастание
#Пример: is_sorted([1, 2, 3, 4]) -> True, is_sorted([1, 3, 2, 4]) -> False
def is_sorted(nums):
    for i in range(1, len(nums)):
        if nums[i - 1] > nums[i]:
            return False
    return True

def check(name, got, expected):
     status = "passed" if got == expected else "failed"
     print(f"{status} {name}: получили {got!r}, ожидали {expected!r}")

if __name__ == "__main__":
    check("is_sorted([3, 1, 2])", is_sorted([3, 1, 2]), False)
    check("is_sorted([1, 2, 3])", is_sorted([1, 2, 3]), True)
    check("is_sorted([5])", is_sorted([5]), True)
    