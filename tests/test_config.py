import os
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from app.config import Settings


class ConfigurationTests(TestCase):
    def test_mysql_port_errors_name_the_setting(self):
        for invalid in ("abc", "0", "65536"):
            with self.subTest(value=invalid), patch.dict(os.environ, {"MYSQL_PORT": invalid}):
                with self.assertRaisesRegex(ValueError, "MYSQL_PORT"):
                    Settings.load()

    def test_invalid_service_url_and_empty_host_list(self):
        settings = Settings.load()
        with self.assertRaisesRegex(ValueError, "RAGFLOW_API_URL"):
            replace(settings, ragflow_url="https://site.invalid:abc")
        with self.assertRaisesRegex(ValueError, "APP_ALLOWED_HOSTS"):
            replace(settings, allowed_hosts=())
