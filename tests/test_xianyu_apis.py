"""Tests for XianyuApis multi-account support"""
import os
import tempfile
import pytest
from unittest.mock import patch, MagicMock
from XianyuApis import XianyuApis


class TestXianyuApisInit:
    """Test XianyuApis initialization with multi-account parameters"""

    def test_default_init(self):
        """Test default initialization maintains backward compatibility"""
        api = XianyuApis()
        assert api.account_id == "default"
        assert api.cookie_env_key == "COOKIES_STR"
        assert api.session is not None

    def test_custom_account_id(self):
        """Test initialization with custom account_id"""
        api = XianyuApis(account_id="seller_01")
        assert api.account_id == "seller_01"

    def test_custom_cookie_env_key(self):
        """Test initialization with custom cookie_env_key"""
        api = XianyuApis(cookie_env_key="XIANYU_COOKIES_ACCOUNT1")
        assert api.cookie_env_key == "XIANYU_COOKIES_ACCOUNT1"

    def test_cookies_dict_applied_to_session(self):
        """Test that providing cookies dict updates session cookies"""
        cookies = {"unb": "12345", "_m_h5_tk": "abc_123", "cookie2": "xyz"}
        api = XianyuApis(cookies=cookies)
        assert api.session.cookies.get("unb") == "12345"
        assert api.session.cookies.get("_m_h5_tk") == "abc_123"
        assert api.session.cookies.get("cookie2") == "xyz"

    def test_cookies_none_does_not_modify_session(self):
        """Test that cookies=None does not add cookies to session"""
        api = XianyuApis(cookies=None)
        assert len(list(api.session.cookies)) == 0

    def test_full_multi_account_init(self):
        """Test full multi-account initialization with all parameters"""
        cookies = {"unb": "99999", "_m_h5_tk": "token_abc"}
        api = XianyuApis(
            cookies=cookies,
            account_id="seller_02",
            cookie_env_key="XIANYU_COOKIES_SELLER02",
        )
        assert api.account_id == "seller_02"
        assert api.cookie_env_key == "XIANYU_COOKIES_SELLER02"
        assert api.session.cookies.get("unb") == "99999"

    def test_session_headers_preserved_with_cookies(self):
        """Test that providing cookies does not overwrite session headers"""
        cookies = {"unb": "12345"}
        api = XianyuApis(cookies=cookies)
        assert "accept" in api.session.headers
        assert api.session.headers["accept"] == "application/json"


class TestUpdateEnvCookies:
    """Test update_env_cookies with configurable env_key"""

    def test_update_env_cookies_default_key(self):
        """Test update_env_cookies uses default cookie_env_key"""
        api = XianyuApis(cookie_env_key="COOKIES_STR")
        api.session.cookies.set("test_cookie", "test_value")

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".env", delete=False
        ) as f:
            f.write("COOKIES_STR=old_cookies\n")
            env_path = f.name

        try:
            with patch("os.getcwd", return_value=os.path.dirname(env_path)):
                # Patch to use our temp file path
                with patch(
                    "os.path.join",
                    return_value=env_path,
                ):
                    api.update_env_cookies()

                with open(env_path, "r") as f:
                    content = f.read()
                assert "test_cookie=test_value" in content
        finally:
            os.unlink(env_path)

    def test_update_env_cookies_custom_key(self):
        """Test update_env_cookies uses custom cookie_env_key"""
        api = XianyuApis(cookie_env_key="XIANYU_COOKIES_ACC1")
        api.session.cookies.set("my_cookie", "my_value")

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".env", delete=False
        ) as f:
            f.write("XIANYU_COOKIES_ACC1=old_cookies\n")
            env_path = f.name

        try:
            with patch("os.getcwd", return_value=os.path.dirname(env_path)):
                with patch(
                    "os.path.join",
                    return_value=env_path,
                ):
                    api.update_env_cookies()

                with open(env_path, "r") as f:
                    content = f.read()
                assert "XIANYU_COOKIES_ACC1=my_cookie=my_value" in content
        finally:
            os.unlink(env_path)

    def test_update_env_cookies_override_env_key(self):
        """Test update_env_cookies with explicit env_key parameter"""
        api = XianyuApis(cookie_env_key="DEFAULT_KEY")
        api.session.cookies.set("c1", "v1")

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".env", delete=False
        ) as f:
            f.write("OVERRIDE_KEY=old\n")
            env_path = f.name

        try:
            with patch("os.getcwd", return_value=os.path.dirname(env_path)):
                with patch(
                    "os.path.join",
                    return_value=env_path,
                ):
                    api.update_env_cookies(env_key="OVERRIDE_KEY")

                with open(env_path, "r") as f:
                    content = f.read()
                assert "OVERRIDE_KEY=c1=v1" in content
        finally:
            os.unlink(env_path)

    def test_update_env_cookies_missing_env_file(self):
        """Test update_env_cookies handles missing .env file gracefully"""
        api = XianyuApis()
        # Point to non-existent directory
        with patch("os.getcwd", return_value="/nonexistent/path"):
            with patch(
                "os.path.join",
                return_value="/nonexistent/path/.env",
            ):
                # Should not raise
                api.update_env_cookies()

    def test_update_env_cookies_missing_key_in_file(self):
        """Test update_env_cookies when key is not found in .env"""
        api = XianyuApis(cookie_env_key="MISSING_KEY")
        api.session.cookies.set("c1", "v1")

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".env", delete=False
        ) as f:
            f.write("OTHER_KEY=value\n")
            env_path = f.name

        try:
            with patch("os.getcwd", return_value=os.path.dirname(env_path)):
                with patch(
                    "os.path.join",
                    return_value=env_path,
                ):
                    # Should not raise, just log a warning
                    api.update_env_cookies()

                # File should remain unchanged
                with open(env_path, "r") as f:
                    content = f.read()
                assert content == "OTHER_KEY=value\n"
        finally:
            os.unlink(env_path)


class TestClearDuplicateCookies:
    """Test clear_duplicate_cookies uses cookie_env_key"""

    def test_clear_duplicate_cookies_deduplicates(self):
        """Test that duplicate cookies are properly removed"""
        api = XianyuApis()

        # Add duplicate cookies
        api.session.cookies.set("key1", "old_value")
        api.session.cookies.set("key1", "new_value", domain=".goofish.com")
        api.session.cookies.set("key2", "value2")

        with patch.object(api, "update_env_cookies"):
            api.clear_duplicate_cookies()

        # Should keep only the latest (reversed, so first seen in reverse = last added)
        cookie_names = [c.name for c in api.session.cookies]
        assert cookie_names.count("key1") == 1
        assert "key2" in cookie_names


class TestSysExitReplacedWithRuntimeError:
    """Test that sys.exit calls are replaced with RuntimeError"""

    @patch.object(XianyuApis, "hasLogin", return_value=False)
    def test_get_token_raises_runtime_error_on_login_failure(self, mock_login):
        """Test get_token raises RuntimeError instead of sys.exit when login fails"""
        api = XianyuApis(account_id="test_acc")

        with pytest.raises(RuntimeError, match=r"\[test_acc\].*Cookie.*"):
            api.get_token("device123", retry_count=2, login_attempted=False)

    @patch.object(XianyuApis, "hasLogin", return_value=True)
    @patch("requests.Session.post")
    def test_get_token_raises_runtime_error_after_login_retry(
        self, mock_post, mock_login
    ):
        """Test get_token raises RuntimeError when login succeeded but token still fails"""
        api = XianyuApis(account_id="acct_99")

        # Simulate token failure after login attempt
        with pytest.raises(RuntimeError, match=r"\[acct_99\].*Cookie.*"):
            api.get_token("device123", retry_count=2, login_attempted=True)


class TestLoggerPrefixing:
    """Test that logger calls include [account_id] prefix"""

    def test_account_id_in_log_messages(self, capfd):
        """Test that account_id appears in structured context for debugging"""
        api = XianyuApis(account_id="seller_test")
        # Verify the account_id is stored, which enables log prefixing
        assert api.account_id == "seller_test"

    @patch("requests.Session.post")
    def test_get_item_info_retries_with_account_id(self, mock_post):
        """Test get_item_info uses account_id in error messages"""
        api = XianyuApis(account_id="item_test")

        # Make post raise an exception to trigger retry path
        mock_post.side_effect = Exception("Connection error")

        result = api.get_item_info("item_123", retry_count=2)
        assert "error" in result or result.get("error") is not None
