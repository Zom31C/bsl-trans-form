"""Сборка служебных узлов и согласование явных и автоматически назначенных ID."""

import re
from collections import defaultdict
from copy import deepcopy

from .schema import COLLECTIONS, DEFAULTS, IMPLICIT, ordering, services
from .xmlio import FormError, element, ensure, parse

META_KEYS = {
    "attrs",
    "header",
    "order",
    "defaults",
    "xml",
    "slots",
    "ids",
    "names",
    "omit",
    "repeatedIds",
    "repeatedNames",
    "copyTitle",
}


def restore(node, meta):
    if meta.keys() - META_KEYS:
        raise FormError(f"Неизвестные данные @data: {meta.keys() - META_KEYS}")
    for key, value in meta.get("header", {}).items():
        if node.tag != "Form":
            raise FormError("Заголовок допустим только для формы")
        if value is None:
            node.attrib.pop(key, None)
        else:
            node.set(key, value)
    for k, v in meta.get("attrs", {}).items():
        if k not in ("name", "id"):
            node.set(k, v)
    explicit = {child.tag for child in node}
    for fragment in meta.get("xml", []):
        child = parse(fragment)
        if child.tag not in explicit:
            node.append(child)
    for tag in meta.get("defaults", []):
        if node.find(tag) is None:
            node.append(element(tag, DEFAULTS[tag]))
    if meta.get("copyTitle") and node.find("Title") is not None and node.find("ToolTip") is None:
        tooltip = deepcopy(node.find("Title"))
        tooltip.tag = "ToolTip"
        node.append(tooltip)
    for tag, value in IMPLICIT.get(node.tag, {}).items():
        if tag not in meta.get("omit", []) and node.find(tag) is None:
            node.append(element(tag, value))
    if (
        node.tag == "Table"
        and node.findtext("DataPath")
        and node.find("RowFilter") is None
        and "RowFilter" not in meta.get("omit", [])
    ):
        node.append(element("RowFilter", **{"xsi:nil": "true"}))
    for group, entries in meta.get("slots", {}).items():
        if group not in COLLECTIONS:
            raise FormError(f"Неизвестная коллекция {group}")
        for pos, source in entries:
            ensure(node, group).insert(pos, parse(source))


def id_space(node, parent):
    if node.tag == "Column":
        return parent
    if node.tag in ("Attribute", "Command"):
        return node.tag
    return "items"


def complete(root, metadata):
    """Резервируем ID из выгрузки до создания новых элементов в каждой коллекции."""
    taken = defaultdict(set)
    repeated = dict(metadata[root].get("repeatedIds", {}))
    pending = []
    for node, meta in metadata.items():
        restore(node, meta)
        rank = ordering(node.tag, meta.get("order"))
        for service in services(node.tag, node.get("name", "")):
            if service.tag in meta.get("omit", []) or node.find(service.tag) is not None:
                continue
            for part in service.iter():
                offset = part.get("id")
                if offset is None:
                    continue
                if offset in meta.get("names", {}):
                    part.set("name", meta["names"][offset])
                if offset in meta.get("ids", {}):
                    part.set("id", meta["ids"][offset])
                elif node.tag != "Form" and node.get("id"):
                    part.set("id", str(int(node.get("id")) + int(offset)))
                elif node.tag != "Form":
                    part.set("id", "")
            node.append(service)
        node[:] = sorted(node, key=lambda c: rank(c.tag))

    def visit(node, parent):
        # ID внутри настроек СКД и произвольных расширений относятся к другой схеме.
        if "id" in node.attrib and "name" in node.attrib:
            key = id_space(node, parent)
            value = node.get("id")
            if value == "":
                pending.append((node, key))
            else:
                if not re.fullmatch(r"-?\d+", value):
                    raise FormError(f"Неверный ID {value!r}")
                if int(value) in taken[key]:
                    if key != "items" or repeated.get(value, 1) <= 1:
                        raise FormError(f"Повторный ID {value} у {node.get('name')}")
                    repeated[value] -= 1
                taken[key].add(int(value))
        for child in node:
            if (
                child.tag in COLLECTIONS
                or child.tag == "AdditionalColumns"
                or ("name" in child.attrib and "id" in child.attrib)
            ):
                visit(child, node)

    visit(root, None)
    numbers = {key: max(ids | {0}) for key, ids in taken.items()}
    for node, key in pending:
        numbers[key] = numbers.get(key, 0) + 1
        node.set("id", str(numbers[key]))
