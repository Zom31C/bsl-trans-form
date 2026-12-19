"""Штатная выгрузка имитируется, архив, CLI и обе стороны преобразования настоящие."""

import io
import subprocess
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from bsl_trans_form import FormError, binary_form_xml
from bsl_trans_form.__main__ import main
from bsl_trans_form.native import _batches
from bsl_trans_form.verify import compare_xml

XML = """<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" version="2.20">
<AutoCommandBar name="ФормаКоманднаяПанель" id="-1"/>
<ChildItems><InputField name="Сумма" id="52"><Visible>true</Visible>
<DataPath>Объект.Сумма</DataPath><Unmapped><Nested flag="1"/></Unmapped>
</InputField></ChildItems></Form>""".encode()


class Native(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.exe = self.root / "1C платформа" / "ibcmd.exe"
        self.exe.parent.mkdir()
        self.exe.touch()
        self.stems = ["Catalogs/Товары/Forms/Список", "Documents/Приход/Forms/Список"]
        self.output = self.root / "Конструктор.bsl"
        self.calls = []
        mock = patch("bsl_trans_form.native.subprocess.run", side_effect=self.run_native)
        mock.start()
        self.addCleanup(mock.stop)

    def run_native(self, args, cwd, **options):
        self.calls.append(args)
        self.assertEqual(args[0], str(self.exe))
        self.assertIn(f"--data={cwd / 'data'}", args)
        if args[1:4] == ["config", "export", "info"]:
            (cwd / "ConfigDumpInfo.xml").write_text(
                '<ConfigDumpInfo><Metadata name="Catalog.Товары.Form.Список" id="id0"/>'
                '<Metadata name="Document.Приход.Form.Список" id="id1"/>'
                '<Metadata name="CommonModule.Тест"/></ConfigDumpInfo>',
                encoding="utf-8",
            )
        elif args[1:3] == ["config", "export"]:
            archive = next((a[6:] for a in args if a.startswith("--out=")), args[-1])
            with zipfile.ZipFile(archive, "w") as z:
                for i, stem in enumerate(self.stems):
                    z.writestr(
                        stem + ".xml", f'<MetaDataObject><Form uuid="id{i}"/></MetaDataObject>'
                    )
                    z.writestr(stem + "/Ext/Form.xml", XML)
        return subprocess.CompletedProcess(args, 0, b"")

    def cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            status = main(list(map(str, args)))
        return status, buf.getvalue()

    def source(self, suffix):
        path = self.root / ("С пробелом" + suffix)
        path.write_bytes(b"fixture")
        return path

    def test_roundtrip(self):
        for ext, form in (
            (".cf", "Справочник.Товары.Список"),
            (".CFE", "Documents/Приход/Forms/Список"),
            (".epf", "Форма1"),
        ):
            with self.subTest(ext=ext):
                if ext == ".epf":
                    self.stems = ["Forms/Форма1"]
                source = self.source(ext)
                code, message = self.cli(
                    "export", source, self.output, "--form", form, "--ibcmd", self.exe, "--force"
                )
                self.assertEqual(code, 0, message)
                self.assertIn(f"--file={source}", self.calls[-1])
                self.assertIn("--archive", self.calls[-1])
                text = self.output.read_text(encoding="utf-8-sig")
                self.assertIn("@id 52", text)
                self.assertNotIn(".Видимость", text)
                result = self.root / "Ext" / "Form.xml"
                self.assertEqual(self.cli("build", self.output, result, "--force")[0], 0)
                compare_xml(XML, result.read_bytes())
                self.assertEqual(self.cli("check", source, "--ibcmd", self.exe)[0], 0)

    def test_errors_and_ambiguity(self):
        source = self.source(".cf")
        with self.assertRaisesRegex(FormError, "Неоднозначный"):
            binary_form_xml(source, "Список", ibcmd=self.exe)
        with self.assertRaisesRegex(FormError, "UUID"):
            binary_form_xml(source, "Список", uuid="other", ibcmd=self.exe)
        self.stems = []
        with self.assertRaisesRegex(FormError, "нет управляемых"):
            binary_form_xml(source, ibcmd=self.exe)
        code, msg = self.cli("export", source, self.output, "--ibcmd", self.root / "missing")
        self.assertEqual(code, 1)
        self.assertIn("ibcmd", msg)
        self.assertFalse(self.output.exists())

    def test_platform_error(self):
        source = self.source(".cfe")
        with patch(
            "bsl_trans_form.native.subprocess.run",
            return_value=subprocess.CompletedProcess([], 1, "Нужна версия 8.3.27".encode()),
        ):
            code, msg = self.cli(
                "export", source, self.output, "--ibcmd", self.exe, "--temp-dir", self.root
            )
        self.assertEqual(code, 1)
        self.assertIn("8.3.27", msg)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob("btf_*")))

    def test_large_config_selection(self):
        source = self.source(".cf")
        with source.open("r+b") as f:
            f.truncate(33 * 1024**2)
        xml = binary_form_xml(source, "Справочник.Товары.Список", ibcmd=self.exe)
        self.assertEqual(xml, XML)
        self.assertIn(f"--load={source}", self.calls[0])
        self.assertIn("Catalog.Товары.Form.Список", self.calls[-1])
        self.assertNotIn("Document.Приход.Form.Список", self.calls[-1])
        self.assertEqual(len(list(_batches(["Ф" * 100] * 500))), 2)
