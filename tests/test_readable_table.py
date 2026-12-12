"""Document sources stay full-length and cannot become executable HTML."""
import unittest
from unittest.mock import patch
from components.readable_table import readable_table


class ReadableTableTests(unittest.TestCase):
    def test_sources_and_labels_are_escaped_without_losing_full_amount(self):
        with patch('components.readable_table.st.html') as render:
            readable_table([{'Source "client"': '<img src=x onerror=alert(1)>', 'Montant': '100 000 000,00 $ CA'}])
        html = render.call_args.args[0]
        self.assertNotIn('<img', html)
        self.assertIn('&lt;img', html)
        self.assertIn('data-label="Source &quot;client&quot;"', html)
        self.assertIn('100 000 000,00 $ CA', html)
        self.assertIn('scope="col"', html)
