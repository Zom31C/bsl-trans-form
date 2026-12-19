"""Интерпретатор декларативных операций конструктора форм."""

import re

from .assemble import complete
from .names import EVENTS, GROUPS, PROPS
from .schema import BY_TAG, FIRST_KIND, KINDS, SERVICES, services
from .syntax import Call, Parser, Ref, string
from .typespec import build_type
from .values import make_property
from .xmlio import NAMESPACES, VERSION, FormError, element, ensure, serialize

PROPERTY = {name.casefold(): key for key, name in PROPS.items()}
EVENT = {name.casefold(): key for key, name in EVENTS.items()}
CLASS = {k.casefold(): k for k in KINDS}
SERVICE = {v.casefold(): k for k, v in SERVICES.items()}


def identifier(value):
    name = string(value)
    if not re.fullmatch(r"[^\W\d]\w*", name):
        raise FormError(f"Недопустимое имя {name!r}")
    return name


def put(node, prop):
    if node.find(prop.tag) is not None:
        raise FormError(f"Повторное свойство {prop.tag} у {node.get('name', node.tag)}")
    node.append(prop)


def set_type(node, value):
    if value != Ref("неопределено") and value is not None:
        put(node, build_type(value))


def set_kind(node, value):
    cls = BY_TAG.get(node.tag)
    if not cls or cls == "ТаблицаФормы":
        raise FormError(f"Нельзя задать вид для {node.tag}")
    if node.tag == "Button":
        put(node, make_property("Button", "Type", value))
        return
    enum, _, tags = KINDS[cls]
    for key, name in tags.items():
        if value == Ref((enum + "." + name).casefold()):
            node.tag = key
            return
    raise FormError(f"Ожидается значение {enum}")


class Builder:
    def __init__(self, var, hint):
        self.root = element("Form", **NAMESPACES, version=VERSION)
        self.refs = {var: self.root, "этаформа": self.root, "форма": self.root}
        self.items = {}
        self.arrays = {}
        self.new_attrs = {}
        self.metadata = {}
        self.bind(self.root, hint)

    def bind(self, node, hint):
        ident, meta = hint
        if ident is not None:
            if node.tag in ("Form", "Parameter"):
                raise FormError(f"Лишний ID для {node.tag}")
            node.set("id", ident)
        self.metadata[node] = meta
        return node

    def resolve(self, path, hint=None):
        if not path:
            return self.root
        if path in self.refs:
            return self.refs[path]
        owner, _, name = path.rpartition(".")
        if name in SERVICE:
            node = self.resolve(owner)
            tag = SERVICE[name]
            existing = node.find(tag)
            if existing is not None:
                return existing
            templates = services(node.tag, node.get("name", ""))
            template = next((t for t in templates if t.tag == tag), None)
            if template is None:
                raise FormError(f"У {path} нет служебного элемента {name}")
            key = template.get("id")
            meta = self.metadata[node]
            template.set("name", meta.get("names", {}).get(key, template.get("name")))
            if node.tag != "Form":
                template.set("id", "")
            node.append(template)
            return self.bind(template, hint or (None, {}))
        if owner and self.collection(owner) == "элементы" and name in self.items:
            return self.items[name]
        raise FormError(f"Неизвестная переменная или родитель {path}")

    def collection(self, path):
        owner, _, name = path.rpartition(".")
        if self.refs.get(owner, self.root if not owner else None) is self.root:
            return name
        return None

    def add_item(self, call, hint):
        call.check(2, 3)
        name = identifier(call.args[0])
        expr = call.args[1]
        if not isinstance(expr, Call) or expr.name != "тип":
            raise FormError('Ожидается Тип("ПолеФормы") или другой тип элемента')
        expr.check(1)
        cls = CLASS.get(string(expr.args[0]).casefold())
        if not cls:
            raise FormError(f"Неизвестный тип элемента {expr.args[0]}")
        parent = self.root
        if len(call.args) == 3 and call.args[2] is not None:
            if not isinstance(call.args[2], Ref):
                raise FormError("Родитель должен быть ссылкой на элемент")
            parent = self.resolve(call.args[2].name)
        if (
            parent.tag not in GROUPS
            and parent.tag not in SERVICES
            and parent.tag not in ("Form", "Table", "SearchControlAddition")
        ):
            raise FormError(f"Нельзя добавить элемент в {parent.tag}")
        if name.casefold() in self.items:
            allowed = self.metadata[self.root].get("repeatedNames", {}).get(name.casefold(), [])
            if (
                not hint[0]
                or hint[0] not in allowed
                or self.items[name.casefold()].get("id") not in allowed
            ):
                raise FormError(f"Повторное имя элемента {name}")
        node = element(FIRST_KIND[cls], name=name, id="")
        self.items[name.casefold()] = node
        ensure(parent, "ChildItems").append(node)
        return self.bind(node, hint)

    def attribute(self, call, hint):
        call.check(2, 5)
        name = identifier(call.args[0])
        path = string(call.args[2]) if len(call.args) > 2 and call.args[2] is not None else ""
        node = element("Column" if path else "Attribute", name=name, id="")
        set_type(node, call.args[1])
        for tag, arg in zip(("Title", "SavedData"), call.args[3:]):
            if arg is not None:
                put(node, make_property(node.tag, tag, arg))
        self.new_attrs[node] = path
        return self.bind(node, hint)

    @staticmethod
    def append(parent, group, node):
        collection = ensure(parent, group)
        if any(c.get("name", "").casefold() == node.get("name").casefold() for c in collection):
            raise FormError(f"Повторное имя в {group}: {node.get('name')}")
        collection.append(node)

    def apply_array(self, call):
        call.check(1)
        ref = call.args[0]
        if not isinstance(ref, Ref) or ref.name not in self.arrays:
            raise FormError("Ожидается массив реквизитов")
        for node in self.arrays.pop(ref.name):
            if node not in self.new_attrs:
                raise FormError("Повторное добавление реквизита")
            path = self.new_attrs.pop(node)
            if not path:
                self.append(self.root, "Attributes", node)
            else:
                parent = next(
                    (
                        a
                        for a in self.root.findall("Attributes/Attribute")
                        if a.get("name").casefold() == path.casefold()
                    ),
                    None,
                )
                if parent is None:
                    raise FormError(f"Не найден реквизит для колонки {path}")
                self.append(parent, "Columns", node)

    def assign(self, target, expr, hint):
        if "." in target or (
            target in PROPERTY and target not in self.refs and not isinstance(expr, Call)
        ):
            owner, _, prop = target.rpartition(".")
            node = self.resolve(owner)
            if prop == "вид":
                set_kind(node, expr)
            elif prop == "тип":
                set_type(node, expr)
            elif prop in PROPERTY:
                put(node, make_property(node.tag, PROPERTY[prop], expr))
            else:
                raise FormError(f"Неизвестное свойство {prop}")
            return
        if self.refs.get(target) is self.root:
            raise FormError("Нельзя переназначить форму")
        if isinstance(expr, Ref):
            self.refs[target] = self.resolve(expr.name, hint)
            return
        if not isinstance(expr, Call):
            raise FormError("Ожидается создание элемента, команды или реквизита")
        path, _, method = expr.name.rpartition(".")
        col = self.collection(path)
        if expr.name == "новый массив":
            expr.check(0)
            self.arrays[target] = []
        elif expr.name == "новый реквизитформы":
            self.refs[target] = self.attribute(expr, hint)
        elif method == "добавить" and col == "элементы":
            self.refs[target] = self.add_item(expr, hint)
        elif method == "добавить" and col in ("команды", "параметры"):
            if col == "команды":
                expr.check(1)
                node = element("Command", name=identifier(expr.args[0]), id="")
                self.append(self.root, "Commands", node)
            else:
                expr.check(1, 2)
                node = element("Parameter", name=identifier(expr.args[0]))
                if len(expr.args) == 2:
                    set_type(node, expr.args[1])
                self.append(self.root, "Parameters", node)
            self.refs[target] = self.bind(node, hint)
        else:
            raise FormError(f"Не поддерживается вызов {expr.name}")

    def invoke(self, call, hint):
        path, _, method = call.name.rpartition(".")
        if method == "установитьдействие":
            call.check(2)
            owner = self.resolve(path)
            events = ensure(owner, "Events")
            name = string(call.args[0])
            event = EVENT.get(name.casefold(), name)
            if name.casefold() == "передудалением":
                event = "BeforeDeleteRow" if owner.tag == "Table" else "BeforeDelete"
            if any(e.get("name") == event for e in events):
                raise FormError(f"Повторное событие {name}")
            events.append(element("Event", string(call.args[1]), name=event))
        elif method == "добавить" and path in self.arrays:
            call.check(1)
            arg = call.args[0]
            if isinstance(arg, Call) and arg.name == "новый реквизитформы":
                node = self.attribute(arg, hint)
            elif isinstance(arg, Ref) and self.refs.get(arg.name) in self.new_attrs:
                node = self.refs[arg.name]
            else:
                raise FormError("Ожидается реквизит формы")
            self.arrays[path].append(node)
        elif method == "изменитьреквизиты" and self.resolve(path) is self.root:
            self.apply_array(call)
        else:
            raise FormError(f"Не поддерживается вызов {call.name}")

    def finish(self):
        if self.new_attrs:
            names = ", ".join(n.get("name") for n in self.new_attrs)
            raise FormError(f"Реквизиты не добавлены через ИзменитьРеквизиты: {names}")
        complete(self.root, self.metadata)
        return serialize(self.root)


def bsl_to_xml(source):
    """Построить строку XML по тексту процедуры или файлу BSL в байтах UTF-8."""
    if isinstance(source, bytes):
        source = source.decode("utf-8-sig")
    parser = Parser(source)
    builder = Builder(*parser.header())
    for line, target, value, hint in parser.statements():
        try:
            if target:
                builder.assign(target, value, hint)
            else:
                builder.invoke(value, hint)
        except FormError as exc:
            raise FormError(f"Строка {line}: {exc}") from exc
        except (KeyError, AttributeError, TypeError, IndexError) as exc:
            raise FormError(f"Строка {line}: повреждены данные @data: {exc}") from exc
    try:
        return builder.finish()
    except (KeyError, AttributeError, TypeError, IndexError) as exc:
        raise FormError(f"Повреждены дополнительные свойства @data: {exc}") from exc
