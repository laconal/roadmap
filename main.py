from functools import lru_cache

@lru_cache
def foo(n: int):
    return n ** n

print(foo(5))
print(foo(6))
print(foo(7))
print(foo(8))
print(foo(9))
print(foo(59))
print(foo(9))
print(foo.cache_info())