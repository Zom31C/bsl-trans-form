"""Файловые команды bsl-trans-form."""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from . import FormError, bsl_to_xml, xml_to_bsl
from .native import BINARY, binary_form_xml, export_layouts
from .verify import compare_xml, verify_file


def output_file(path, text, force):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\n", "\r\n").encode("utf-8-sig")
    if not force:
        try:
            with path.open("xb") as file:
                file.write(data)
        except FileExistsError as exc:
            raise FormError(f"{path} уже существует. Для замены укажите --force") from exc
        return
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            name = Path(tmp.name)
            tmp.write(data)
        os.replace(name, path)
    finally:
        if name is not None:
            name.unlink(missing_ok=True)


def check_files(paths, jobs):
    if jobs == 1:
        yield from map(verify_file, paths)
    else:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max_workers=jobs) as pool:
            yield from pool.map(verify_file, paths, chunksize=20)


def native_options(cmd):
    cmd.add_argument("--ibcmd", type=Path, help="исполняемый файл ibcmd нужной версии 1С")
    cmd.add_argument("--temp-dir", type=Path, help="каталог для временной выгрузки 1С")


def main(argv=None):
    cli = argparse.ArgumentParser(
        prog="bsl-trans-form", description="Конструктор управляемых форм 1С"
    )
    commands = cli.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("build", "Создать Ext/Form.xml из процедуры BSL"),
        ("export", "Получить процедуру BSL из Ext/Form.xml, CF, CFE или EPF"),
    ):
        cmd = commands.add_parser(name, help=help_text, description=help_text)
        cmd.add_argument("source", type=Path, help="исходный файл")
        cmd.add_argument("output", type=Path, help="файл результата")
        cmd.add_argument("--force", action="store_true", help="заменить существующий результат")
        if name == "export":
            native_options(cmd)
            cmd.add_argument(
                "--form", help="путь формы, например Справочник.Организации.ФормаЭлемента"
            )
            cmd.add_argument(
                "--code-only",
                action="store_true",
                help="только для чтения, без ID и дополнительных данных XML",
            )
    check = commands.add_parser("check", help="Проверить восстановление формы без записи файлов")
    check.add_argument(
        "sources", nargs="+", type=Path, help="Form.xml, BSL, каталог выгрузки или файл CF/CFE/EPF"
    )
    native_options(check)
    check.add_argument(
        "-j", "--jobs", type=int, default=1, metavar="N", help="число процессов для проверки"
    )
    args = cli.parse_args(argv)
    errors = (OSError, ValueError, RecursionError)
    if args.action == "check":
        if not 1 <= args.jobs <= 60:
            cli.error("Число процессов должно быть от 1 до 60")
        passed = failed = 0
        paths = []
        for path in args.sources:
            if path.suffix.lower() in BINARY and not path.is_dir():
                try:
                    with export_layouts(path, ibcmd=args.ibcmd, temp_dir=args.temp_dir) as layouts:
                        if not layouts.keys:
                            raise FormError("Нет управляемых форм")
                        for key in layouts.keys:
                            try:
                                xml = layouts.read(key)
                                compare_xml(xml, bsl_to_xml(xml_to_bsl(xml)))
                                passed += 1
                            except errors as exc:
                                print(f"{path} / {key} — {exc}", file=sys.stderr)
                                failed += 1
                except errors as exc:
                    print(f"{path} — {exc}", file=sys.stderr)
                    failed += 1
                continue
            matches = list(path.rglob("Form.xml")) if path.is_dir() else [path]
            if not matches:
                print(f"{path}: не найдено ни одного Form.xml", file=sys.stderr)
                failed += 1
            paths.extend(matches)
        for error in check_files(paths, args.jobs):
            if error:
                print(error, file=sys.stderr)
                failed += 1
            else:
                passed += 1
        print(f"Проверено форм: {passed + failed}. Совпало: {passed}. Ошибок: {failed}.")
        return 0 if passed and not failed else 1
    try:
        if args.source.resolve() == args.output.resolve():
            raise FormError("Выберите отдельный файл для результата")
        if args.action == "export" and args.source.suffix.lower() in BINARY:
            if args.output.suffix.lower() != ".bsl":
                raise FormError("Для экспорта формы укажите файл результата .bsl")
            if args.output.exists() and not args.force:
                raise FormError(f"{args.output} уже существует. Для замены укажите --force")
            source = binary_form_xml(
                args.source, args.form, ibcmd=args.ibcmd, temp_dir=args.temp_dir
            )
        else:
            if args.action == "export" and (args.form or args.ibcmd or args.temp_dir):
                raise FormError(
                    "--form, --ibcmd и --temp-dir применяются только к двоичным файлам 1С"
                )
            source = args.source.read_bytes()
        if args.action == "build":
            result = bsl_to_xml(source)
        elif args.code_only:
            result = xml_to_bsl(source, code_only=True)
        else:
            result = xml_to_bsl(source)
            compare_xml(source, bsl_to_xml(result))
        output_file(args.output, result, args.force)
    except errors as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    print(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
