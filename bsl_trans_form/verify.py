"""Проверка содержимого формы после двойного преобразования."""

from .compiler import bsl_to_xml
from .exporter import xml_to_bsl
from .xmlio import FormError, read_form


def _compare(left, right, path):
    where = f"{path}/{left.tag}"
    if left.get("name"):
        where += f"[{left.get('name')}]"
    if left.tag != right.tag:
        raise FormError(f"{where}: получен узел {right.tag}")
    if left.attrib != right.attrib:
        keys = sorted(
            k for k in left.attrib.keys() | right.attrib.keys() if left.get(k) != right.get(k)
        )
        raise FormError(f"{where}: различаются атрибуты {', '.join(keys)}")
    if left.text != right.text or left.tail != right.tail:
        raise FormError(f"{where}: различается текст")
    if len(left) != len(right):
        raise FormError(f"{where}: вместо {len(left)} узлов получено {len(right)}")
    for x, y in zip(left, right):
        _compare(x, y, where)


def compare_xml(original, rebuilt):
    """Проверить структуру, порядок, значения, префиксы и ID, игнорируя отступы."""
    _compare(read_form(original), read_form(rebuilt), "")


def verify_file(path):
    """Вернуть диагностику одного файла для пакетной проверки."""
    try:
        source = path.read_bytes()
        xml = bsl_to_xml(source) if path.suffix.casefold() == ".bsl" else source
        compare_xml(xml, bsl_to_xml(xml_to_bsl(xml)))
    except (OSError, ValueError, RecursionError) as exc:
        return f"{path}: {exc}"
    return None
