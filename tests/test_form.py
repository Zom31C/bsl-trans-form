"""Небольшие синтетические формы и открытый пример проекта."""

import unittest
from pathlib import Path

from bsl_trans_form import FormError, bsl_to_xml, xml_to_bsl
from bsl_trans_form.verify import compare_xml
from bsl_trans_form.xmlio import parse

BASE = Path(__file__).resolve().parents[1]
EXAMPLE = BASE / "examples" / "Заказ.bsl"


def build(body):
    return bsl_to_xml("Процедура Макет(Ф)\n" + body + "\nКонецПроцедуры")


def form(body):
    return (
        '<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" '
        'xmlns:v8="http://v8.1c.ru/8.1/data/core" version="2.20">'
        '<AutoCommandBar name="Панель" id="-1"/>' + body + "</Form>"
    )


class Forms(unittest.TestCase):
    def roundtrip(self, xml):
        code = xml_to_bsl(xml)
        result = bsl_to_xml(code)
        compare_xml(xml, result)
        self.assertEqual(code, xml_to_bsl(result))
        return code

    def test_example(self):
        xml = bsl_to_xml(EXAMPLE.read_bytes())
        compare_xml((EXAMPLE.parent / "Ext" / "Form.xml").read_bytes(), xml)
        code = self.roundtrip(xml)
        self.assertNotIn("@data", code)
        root = parse(xml)
        self.assertEqual(root.findtext("Commands/Command/Action"), "РассчитатьИтог")
        self.assertEqual(root.findtext("ChildItems/Button/CommandName"), "Form.Command.Рассчитать")
        self.assertEqual(root.findtext(".//CheckBoxField/Events/Event"), "ДоставкаПриИзменении")
        self.assertEqual(root.find(".//CheckBoxField/Events/Event").get("name"), "OnChange")
        self.assertEqual(len(root.findall(".//Columns/Column")), 2)
        self.assertIn("<v8:FractionDigits>2</v8:FractionDigits>", xml)
        self.assertIn("<v8:Length>120</v8:Length>", xml)
        self.assertIsNotNone(root.find("ChildItems/Table/SearchControlAddition"))
        ids = [int(el.get("id")) for el in root.find("ChildItems").iter() if "id" in el.attrib]
        self.assertEqual(ids, list(range(1, 30)))

    def test_small_edit_keeps_other_properties(self):
        xml = form("""<ChildItems><InputField name="Поле" id="9">
          <DataPath>Объект.Имя</DataPath><Width>12</Width>
          <Font custom="1"><v8:Name>Шрифт</v8:Name></Font>
          <ContextMenu name="Меню" id="42"/><ExtendedTooltip name="Подсказка" id="15"/>
        </InputField></ChildItems>""")
        code = self.roundtrip(xml)
        self.assertIn(".Ширина = 12;", code)
        result = bsl_to_xml(code.replace("Ширина = 12", "Ширина = 37"))
        compare_xml(xml.replace(">12<", ">37<"), result)

    def test_defaults(self):
        xml = form("""<ChildItems><UsualGroup name="Блок" id="7">
         <Visible>true</Visible><Enabled>true</Enabled><ReadOnly>false</ReadOnly>
         <Behavior>Usual</Behavior><ShowTitle>true</ShowTitle>
         <ExtendedTooltip name="БлокРасширеннаяПодсказка" id="8"/>
         <ChildItems><InputField name="Поле" id="3"><Visible>false</Visible></InputField></ChildItems>
         </UsualGroup></ChildItems>""")
        code = self.roundtrip(xml).split("КонецПроцедуры")[0]
        self.assertNotIn("Истина", code)
        for word in (
            "ТолькоПросмотр",
            "Поведение",
            "ОтображатьЗаголовок",
            "РасширеннаяПодсказка",
            "ВидПоляФормы",
            "ВидГруппыФормы",
        ):
            self.assertNotIn(word, code)
        self.assertIn(".Видимость = Ложь;", code)

    def test_language_and_escaping(self):
        xml = build("""Ф.Заголовок = НСтр("ru = 'Рыба & ""Соус""'; en = 'It''s a fish'");
            Ф.УстановитьДействие("ПриОткрытии", "Показать");
            Э = Элементы.Добавить("Надпись", Тип("ДекорацияФормы"));
            Э.Заголовок = "Строка; // текст
            |Новая строка и <тег>"; // обычный комментарий
        """)
        code = self.roundtrip(xml)
        self.assertIn("НСтр(", code)
        self.assertIn("It''s a fish", code)
        self.assertIn("Рыба &amp;", xml)
        self.assertIn('name="OnOpen"', xml)
        self.assertIn('formatted="false"', xml)
        self.assertIn("Строка; // текст\nНовая строка", xml)

    def test_types_parameters_and_commands(self):
        xml = build("""Р = Новый Массив();
          А = Новый РеквизитФормы("Объект", Новый ОписаниеТипов("ВнешняяОбработкаОбъект.Чек"));
          А.ОсновнойРеквизит = Истина;
          Р.Добавить(А);
          Р.Добавить(Новый РеквизитФормы("Значение", Новый ОписаниеТипов("Строка, Число",
            , Новый КвалификаторыЧисла(8, 2, ДопустимыйЗнак.Неотрицательный),
            Новый КвалификаторыСтроки(6, ДопустимаяДлина.Фиксированная))));
          Р.Добавить(Новый РеквизитФормы("ДатаС", Новый ОписаниеТипов("Дата",
            , , , Новый КвалификаторыДаты(ЧастиДаты.Дата))));
          ИзменитьРеквизиты(Р);
          П = Ф.Параметры.Добавить("Склад", Новый ОписаниеТипов("СправочникСсылка.Склады"));
          П.КлючевойПараметр = Истина;
          К = Команды.Добавить("Открыть");
          К.Действие = "Открыть";
          Б = Элементы.Добавить("Открыть", Тип("КнопкаФормы"), Ф.КоманднаяПанель);
          Б.Вид = ВидКнопкиФормы.КнопкаКоманднойПанели;
          Б.ИмяКоманды = "Открыть";
        """)
        self.roundtrip(xml)
        for text in (
            "cfg:CatalogRef.Склады",
            "cfg:ExternalDataProcessorObject.Чек",
            "Nonnegative",
            "Fixed",
            "<v8:DateFractions>Date<",
            "<KeyParameter>true<",
            "<Type>CommandBarButton<",
            "<MainAttribute>true<",
        ):
            self.assertIn(text, xml)

    def test_raw_nodes_and_unknown_widget(self):
        xml = form("""<ChildItems>
        <FutureItem id="89" name="Будущее"><Unknown/></FutureItem>
        <LabelField name="Тест" id="2"><Unknown/><Unknown a="b"/></LabelField>
        </ChildItems><Attributes><Attribute name="Список" id="1">
          <Type><v8:Type>cfg:DynamicList</v8:Type></Type>
          <Settings xmlns:d="urn:custom"><d:Query>ВЫБРАТЬ 1
КАК Поле</d:Query></Settings>
        </Attribute></Attributes>""")
        code = self.roundtrip(xml)
        self.assertIn('ОписаниеТипов("ДинамическийСписок")', code)
        self.assertNotIn("ВЫБРАТЬ", code.split("КонецПроцедуры")[0])

    def test_non_sequential_ids_and_new_items(self):
        xml = form("""<ChildItems>
            <LabelField id="303" name="Текст"/>
            <LabelDecoration id="281" name="Метка">
            <ContextMenu name="Меню" id="303"/>
            </LabelDecoration>
            </ChildItems>""")
        code = self.roundtrip(xml)
        code = code.replace(
            "КонецПроцедуры",
            'Новое = Элементы.Добавить("Новое", Тип("ПолеФормы"));\nКонецПроцедуры',
        )
        result = parse(bsl_to_xml(code))
        self.assertEqual(result.find(".//InputField").get("id"), "304")

    def test_no_parameter_and_arbitrary_case(self):
        xml = bsl_to_xml("""\ufeff&НаСервере
        ПРОЦЕДУРА Макет()
            ЭтаФорма.Заголовок = "Форма";
            Блок = элементы.добавить("Вкладки", тип("ГруппаФормы"));
            блок.вид = ВидГруппыФормы.Страницы;
            В = Элементы.Добавить("Первая", Тип("ГруппаФормы"), Элементы.Вкладки);
            В.Вид = ВидГруппыФормы.Страница;
        КонецПроцедуры""")
        self.roundtrip(xml)
        self.assertIsNotNone(parse(xml).find("ChildItems/Pages/ChildItems/Page"))

    def test_repeated_group_names_from_dump(self):
        source = form("""<ChildItems>
            <UsualGroup name="Выбор" id="3"/>
            <UsualGroup name="Данные" id="9"><ChildItems>
                <UsualGroup name="Выбор" id="1"/>
            </ChildItems></UsualGroup>
        </ChildItems>""")
        code = self.roundtrip(source)
        self.assertIn("ГруппаВыбор2 = ", code)

    def test_same_event_has_different_xml_names(self):
        xml = build("""
            Т = Ф.Элементы.Добавить("Строки", Тип("ТаблицаФормы"));
            Т.УстановитьДействие("ПередУдалением", "УдалениеСтроки");
            П = Ф.Элементы.Добавить("Встречи", Тип("ПолеФормы"));
            П.Вид = ВидПоляФормы.ПолеПланировщика;
            П.УстановитьДействие("ПередУдалением", "УдалениеВстречи");
        """)
        self.roundtrip(xml)
        self.assertIn('name="BeforeDeleteRow"', xml)
        self.assertIn('name="BeforeDelete"', xml)

    def test_events_procedure_and_code_only(self):
        xml = bsl_to_xml("""&НаСервере
            Процедура ПриСозданииНаСервере(Отказ, СтандартнаяОбработка)
                Поле = Элементы.Добавить("ПолеДлинноеИмяДляОтбора", Тип("ПолеФормы"));
                Поле.Доступность = Истина;
                Поле.Заголовок = "Показать";
                Поле.Подсказка = "Показать";
            КонецПроцедуры""")
        self.roundtrip(xml)
        view = xml_to_bsl(xml, code_only=True)
        self.assertEqual(view.count("Показать"), 1)
        self.assertNotIn("@", view)
        self.assertNotIn(".Доступность", view)

    def test_search_buttons(self):
        xml = build("""
            П = Элементы.Добавить("Поиск", Тип("ДополнениеЭлементаФормы"));
            П.Вид = ВидДополненияЭлементаФормы.УправлениеПоиском;
            К = Элементы.Добавить("Фильтр", Тип("КнопкаФормы"), П);
            К.Вид = ВидКнопкиФормы.КнопкаКоманднойПанели;
        """)
        self.roundtrip(xml)
        self.assertIsNotNone(parse(xml).find("ChildItems/SearchControlAddition/ChildItems/Button"))

    def test_diagnostics(self):
        cases = [
            ('Выполнить("Код");', "Не поддерживается"),
            ('А = Элементы.Добавить("А", Тип("ПолеФормы"), НетРодителя);', "родитель"),
            ('А = Элементы.Добавить("А", Тип("ЧтоТо"));', "Неизвестный тип"),
            ("Ф.НеСуществующее = Истина;", "Неизвестное свойство"),
            ('Ф.Заголовок = "Ой"', "ожидается ;"),
            ("Ф.Ширина = 2; // @x 5", "Нет данных"),
            (
                (
                    'А = Элементы.Добавить("А", Тип("ПолеФормы")); // @id 1\n'
                    'Б = Элементы.Добавить("Б", Тип("ПолеФормы")); // @id 1'
                ),
                "Повторный ID",
            ),
            (
                (
                    'А = Элементы.Добавить("А", Тип("ПолеФормы"));\n'
                    'Б = Элементы.Добавить("а", Тип("ПолеФормы"));'
                ),
                "Повторное имя",
            ),
            (
                'А = Новый РеквизитФормы("Тест", Новый ОписаниеТипов("Строка"));',
                "ИзменитьРеквизиты",
            ),
        ]
        for body, message in cases:
            with self.subTest(body=body), self.assertRaisesRegex(FormError, message):
                build(body)

    def test_reject_invalid_xml(self):
        for bad in [
            "<MetaDataObject/>",
            "<Form>",
            "<!DOCTYPE Form><Form/>",
            "<Form xmlns='other'/>",
        ]:
            with self.subTest(bad=bad), self.assertRaises(FormError):
                xml_to_bsl(bad)
