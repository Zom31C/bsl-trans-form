import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from bsl_trans_form.__main__ import main
from bsl_trans_form.verify import compare_xml

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "Заказ.bsl"


class Commands(unittest.TestCase):
    def run_cli(self, *args):
        messages = io.StringIO()
        with redirect_stdout(messages), redirect_stderr(messages):
            status = main([str(arg) for arg in args])
        return status, messages.getvalue()

    def test_build_export_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            xml = directory / "Форма" / "Ext" / "Form.xml"
            bsl = directory / "Конструктор.bsl"
            self.assertEqual(self.run_cli("build", EXAMPLE, xml)[0], 0)
            self.assertTrue(xml.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertEqual(self.run_cli("export", xml, bsl)[0], 0)
            self.assertIn("@id", bsl.read_text(encoding="utf-8-sig"))
            self.assertEqual(self.run_cli("check", directory, bsl)[0], 0)
            new = directory / "Собрано.xml"
            self.assertEqual(self.run_cli("build", bsl, new)[0], 0)
            compare_xml(xml.read_bytes(), new.read_bytes())
            self.assertEqual(self.run_cli("export", "--code-only", xml, bsl, "--force")[0], 0)
            self.assertNotIn("@id", bsl.read_text(encoding="utf-8-sig"))

    def test_failure_no_damage(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            self.assertEqual(self.run_cli("check", directory)[0], 1)
            target = directory / "Form.xml"
            target.write_bytes(b"keep")
            status, msg = self.run_cli("build", EXAMPLE, target)
            self.assertEqual(status, 1)
            self.assertIn("--force", msg)
            self.assertEqual(self.run_cli("build", target, target, "--force")[0], 1)
            bad = directory / "Bad.bsl"
            bad.write_text("Процедура Новая()\nВыполнить(Код);\nКонецПроцедуры", encoding="utf-8")
            status, msg = self.run_cli("build", bad, target, "--force")
            self.assertEqual(status, 1)
            self.assertIn("Строка 2", msg)
            self.assertEqual(target.read_bytes(), b"keep")
