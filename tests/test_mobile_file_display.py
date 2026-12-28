"""The native WebKit upload chips truncate names; list originals safely."""
import unittest
from streamlit.testing.v1 import AppTest


class MobileFileDisplayTests(unittest.TestCase):
    def test_selected_files_have_distinct_complete_literal_names(self):
        script = r"""
from types import SimpleNamespace
from components.dossier_workflow import _show_selected_filenames
_show_selected_filenames([
    SimpleNamespace(name='facture-A-mobile-QA.txt'),
    SimpleNamespace(name='facture-B-mobile-QA.txt'),
    SimpleNamespace(name='[literal](https://example.invalid)<test>\nname.txt'),
])
"""
        result = AppTest.from_string(script).run(timeout=20)
        self.assertEqual(list(result.exception), [])
        self.assertEqual(result.caption[0].value, "Fichiers sélectionnés — noms complets :")
        self.assertEqual(result.text[0].value,
            "1. facture-A-mobile-QA.txt\n2. facture-B-mobile-QA.txt\n"
            "3. [literal](https://example.invalid)<test>�name.txt")

    def test_no_file_means_no_file_list(self):
        result = AppTest.from_string(
            "from components.dossier_workflow import _show_selected_filenames\n"
            "_show_selected_filenames([])"
        ).run(timeout=20)
        self.assertEqual(list(result.exception), [])
        self.assertEqual(list(result.caption), [])
        self.assertEqual(list(result.text), [])
