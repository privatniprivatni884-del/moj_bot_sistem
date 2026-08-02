"""Tests for logging configuration."""
import logging
import os
from unittest.mock import patch

from src.logging_config import setup_logging


class TestLoggingConfig:
    def test_setup_logging_default_info(self):
        """Test that default log level is INFO."""
        setup_logging()
        assert logging.getLogger().level == logging.INFO

    def test_setup_logging_debug(self):
        """Test that DEBUG level can be set."""
        setup_logging("DEBUG")
        assert logging.getLogger().level == logging.DEBUG

    def test_setup_logging_from_env(self):
        """Test that log level can be read from environment."""
        with patch.dict(os.environ, {"LOG_LEVEL": "WARNING"}):
            setup_logging()
            assert logging.getLogger().level == logging.WARNING

    def test_setup_logging_quiet_httpx(self):
        """Test that httpx logger is set to WARNING."""
        setup_logging()
        assert logging.getLogger("httpx").level == logging.WARNING

    def test_setup_logging_quiet_apscheduler(self):
        """Test that apscheduler logger is set to WARNING."""
        setup_logging()
        assert logging.getLogger("apscheduler").level == logging.WARNING
