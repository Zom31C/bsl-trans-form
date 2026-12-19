"""Двустороннее преобразование управляемых форм 1С."""

from .compiler import bsl_to_xml
from .exporter import xml_to_bsl
from .native import binary_form_xml
from .xmlio import FormError

__all__ = ["FormError", "binary_form_xml", "bsl_to_xml", "xml_to_bsl"]
