"""Odczyt stałych '#define NAZWA wartość' z nagłówków C w common/."""
import os
import re

COMMON_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))

_DEFINE = re.compile(r'^\s*#define\s+(\w+)\s+("[^"]*"|\S+)')


def parse_defines(path):
    """Zwraca {nazwa: int albo bytes}. Definicje bez wartości liczbowej/tekstowej są pomijane."""
    values = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = _DEFINE.match(line)
            if not m:
                continue
            name, raw = m.groups()
            if raw.startswith('"'):
                values[name] = raw[1:-1].encode()
                continue
            try:
                values[name] = int(raw, 0)
            except ValueError:
                pass
    return values


def common_header(name):
    """Stałe z pliku common/<name>."""
    return parse_defines(os.path.join(COMMON_DIR, name))
