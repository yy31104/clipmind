from __future__ import annotations

import unittest
from unittest.mock import patch

from clipmind import fetch
from clipmind.config import Settings


class FetchErrorTests(unittest.TestCase):
    def test_generic_page_failure_suggests_a_direct_video_or_file(self) -> None:
        error = fetch._fetch_error(["ERROR: Unsupported URL: https://example.org/demo"], platform="web")
        self.assertEqual(error.code, "link_unavailable")
        self.assertNotIn("expired", error.user_message)
        self.assertIn("direct", error.action)
        self.assertIn("local", error.action)
        self.assertNotIn("example.org", error.user_message + error.action)

    def test_fresh_cookie_failure_is_safe_and_actionable(self) -> None:
        error = fetch._fetch_error(
            [
                "chrome cookies: ERROR: Fresh cookies are needed",
                "safari cookies: Operation not permitted: /Users/private/Cookies",
            ]
        )

        self.assertEqual(error.code, "cookies_stale")
        self.assertIn("Chrome", error.action)
        self.assertNotIn("/Users/", str(error))
        self.assertNotIn("Safari", str(error))

    def test_expired_link_has_a_fresh_link_recovery_action(self) -> None:
        error = fetch._fetch_error(["ERROR: Unsupported URL"])

        self.assertEqual(error.code, "link_unavailable")
        self.assertIn("fresh share link", error.action)

    def test_failure_categories_remain_distinct(self) -> None:
        cases = {
            "ERROR: This is a private video": "private_video",
            "ERROR: login required": "login_required",
            "ERROR: Operation not permitted while reading cookies": "cookies_unavailable",
            "ERROR: connection reset": "media_fetch_failed",
        }
        for diagnostic, code in cases.items():
            with self.subTest(code=code):
                self.assertEqual(fetch._fetch_error([diagnostic]).code, code)

    def test_the_user_message_never_carries_the_raw_diagnostic(self) -> None:
        error = fetch._fetch_error(
            ["ERROR: /Users/private/Library/Cookies could not be opened"]
        )

        self.assertNotIn("/Users/", str(error))
        self.assertNotIn("/Users/", error.action)

    def test_access_denials_have_distinct_recovery_advice(self) -> None:
        cases = [
            ("Login is required to watch this video", "login_required", "sign in"),
            ("The web client only works when logged-in", "login_required", "sign in"),
            ("This video is only available to registered users", "login_required", "sign in"),
            ("You must be logged in to view this video", "login_required", "sign in"),
            ("Authentication required", "login_required", "sign in"),
            ("This video is no longer available because it was deleted", "video_removed", "removed"),
            ("Video has been removed by the uploader.", "video_removed", "removed"),
            ("This video is not available in your country", "geo_restricted", "region"),
            ("The uploader has not made this video available in your country", "geo_restricted", "region"),
            ("This content is geo-restricted", "geo_restricted", "region"),
            ("\u8be5\u89c6\u9891\u5df2\u88ab\u5220\u9664", "video_removed", "removed"),
            ("\u5f53\u524d\u5730\u533a\u4e0d\u53ef\u89c2\u770b", "geo_restricted", "region"),
            ("\u8bf7\u5148\u767b\u5f55", "login_required", "sign in"),
        ]
        for message, code, word in cases:
            with self.subTest(message=message):
                error = fetch._fetch_error(["ERROR: " + message], platform="web")
                self.assertEqual(error.code, code)
                self.assertIn(word, error.user_message.lower())
                self.assertTrue(error.action)
                self.assertNotIn("Chrome", error.user_message + error.action)

    def test_ambiguous_source_diagnostics_preserve_uncertainty(self) -> None:
        for message, code, words in [
            ("[BiliBili] This video may be deleted or geo-restricted. Try a VPN or proxy.",
             "removed_or_restricted", ("may", "removed", "region")),
            ("[vimeo] Authentication may be needed due to your location. Use --cookies",
             "login_may_be_required", ("may", "sign in", "location")),
        ]:
            with self.subTest(code=code):
                error = fetch._fetch_error([
                    "could not copy Chrome cookie database",
                    "ERROR: " + message + " https://example.com/?token=PRIVATE",
                    "ERROR: connection reset",
                ], platform="web")
                self.assertEqual(error.code, code)
                for word in words:
                    self.assertIn(word, error.user_message.lower())
                for private in ("PRIVATE", "VPN", "proxy", "cookies", "example.com"):
                    self.assertNotIn(private, error.user_message + error.action)

    def test_http_statuses_and_url_slugs_do_not_establish_a_cause(self) -> None:
        for message in ("HTTP Error 403: Forbidden", "HTTP Error 404: Not Found",
                        "Unsupported URL: https://example.org/geo-restricted/video-deleted",
                        "Requested format is not available", "not logged in, retrying"):
            code = fetch._fetch_error([message], platform="web").code
            self.assertIn(code, {"media_fetch_failed", "link_unavailable"})

    def test_link_diagnostics_do_not_log_private_query_values(self) -> None:
        with self.assertLogs("clipmind.fetch", level="WARNING") as logs:
            fetch._fetch_error(["Login required https://example.com/v?token=PRIVATE"])
        self.assertIn("login_required", logs.output[0])
        self.assertNotIn("PRIVATE", logs.output[0])

    def test_safari_is_not_a_default_cookie_source(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            configured = Settings.from_env()

        self.assertEqual(configured.cookie_sources, ("chrome", "-"))

    def test_settings_are_rebuilt_from_the_current_environment(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "CLIPMIND_SAMPLE_FPS": "3.5",
                "CLIPMIND_OCR_LANGUAGES": "en-US, ja-JP",
            },
            clear=True,
        ):
            first = Settings.from_env()
        with patch.dict(
            "os.environ",
            {"CLIPMIND_SAMPLE_FPS": "1.25"},
            clear=True,
        ):
            second = Settings.from_env()

        self.assertEqual(first.sample_fps, 3.5)
        self.assertEqual(first.ocr_languages, ("en-US", "ja-JP"))
        self.assertEqual(second.sample_fps, 1.25)
        self.assertNotEqual(first.sample_fps, second.sample_fps)

    def test_invalid_numeric_environment_values_fall_back_safely(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "CLIPMIND_SAMPLE_FPS": "not-a-number",
                "CLIPMIND_MAX_VIDEOS": "not-an-integer",
            },
            clear=True,
        ):
            configured = Settings.from_env()

        self.assertEqual(configured.sample_fps, 2.0)
        self.assertEqual(configured.max_videos, 4)

    def test_provider_choices_are_runtime_configuration(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "CLIPMIND_ASR_PROVIDER": "FASTER-WHISPER",
                "CLIPMIND_OCR_PROVIDER": "TESSERACT",
            },
            clear=True,
        ):
            configured = Settings.from_env()

        self.assertEqual(configured.asr_provider, "faster-whisper")
        self.assertEqual(configured.ocr_provider, "tesseract")


def failure(reason: str, *, label: str = "chrome cookies", strategy: str = "chrome"):
    return fetch.AttemptFailure(strategy=strategy, label=label, reason=reason)


class FailureClassificationTests(unittest.TestCase):
    """Which attempt explains the failure, across all of them."""

    def test_the_explaining_rung_wins_even_from_outside_a_fixed_window(self) -> None:
        failures = [
            failure("ERROR: This is a private video", label="chrome cookies"),
            failure("ERROR: connection reset", label="firefox cookies"),
            failure("ERROR: connection reset", label="edge cookies"),
            failure("ERROR: connection reset", label="brave cookies"),
            failure("ERROR: connection reset", label="no cookies"),
            failure("ERROR: connection reset", label="cookie file"),
        ]

        # The one rung that explains anything is the first of six. A window over
        # the last four would never see it.
        self.assertEqual(
            fetch.classify_failures(failures, platform="douyin").code, "private_video"
        )

    def test_a_platform_permission_error_is_not_read_as_a_cookie_problem(self) -> None:
        # Every browser rung is labelled "<browser> cookies", so a classifier
        # reading the label would call this a cookie failure.
        result = fetch.classify_failures(
            [failure("ERROR: [douyin] Permission denied by the uploader")],
            platform="douyin",
        )

        self.assertNotEqual(result.code, "cookies_unavailable")
        self.assertEqual(result.code, "media_fetch_failed")

    def test_a_permission_error_about_cookies_still_classifies(self) -> None:
        self.assertEqual(
            fetch.classify_failures(
                [failure("Operation not permitted while reading cookies")]
            ).code,
            "cookies_unavailable",
        )

    def test_an_adapter_may_classify_a_failure_the_shared_rules_miss(self) -> None:
        class Adapter:
            name = "example"

            def classify_failure(self, attempt):
                if "geo restricted" in attempt.reason.lower():
                    return "link_unavailable"
                return None

        result = fetch.classify_failures(
            [failure("ERROR: geo restricted in your region")],
            adapter=Adapter(),
            platform="example",
        )

        self.assertEqual(result.code, "link_unavailable")

    def test_an_adapter_without_the_hook_keeps_the_shared_rules(self) -> None:
        class Adapter:
            name = "legacy"

        self.assertEqual(
            fetch.classify_failures(
                [failure("ERROR: This is a private video")],
                adapter=Adapter(),
                platform="legacy",
            ).code,
            "private_video",
        )

    def test_an_adapter_hook_that_raises_does_not_break_classification(self) -> None:
        class Adapter:
            name = "broken"

            def classify_failure(self, attempt):
                raise RuntimeError("plugin defect")

        with self.assertLogs("clipmind.fetch", level="ERROR"):
            result = fetch.classify_failures(
                [failure("ERROR: This is a private video")],
                adapter=Adapter(),
                platform="broken",
            )

        self.assertEqual(result.code, "private_video")

    def test_an_adapter_returning_an_unknown_code_falls_back(self) -> None:
        class Adapter:
            name = "inventive"

            def classify_failure(self, attempt):
                return "totally_made_up"

        with self.assertLogs("clipmind.fetch", level="WARNING"):
            result = fetch.classify_failures(
                [failure("ERROR: This is a private video")],
                adapter=Adapter(),
                platform="inventive",
            )

        self.assertEqual(result.code, "private_video")

    def test_a_hook_returning_a_non_string_is_ignored_not_fatal(self) -> None:
        # "Unknown values are ignored" has to hold for values that are not even
        # hashable, or the contract fails on the way to checking it.
        for value in (["private_video"], {"code": "x"}, 7, object()):
            with self.subTest(value=type(value).__name__):

                class Adapter:
                    name = "inventive"

                    def classify_failure(self, attempt, _value=value):
                        return _value

                with self.assertLogs("clipmind.fetch", level="WARNING"):
                    result = fetch.classify_failures(
                        [failure("ERROR: This is a private video")],
                        adapter=Adapter(),
                        platform="inventive",
                    )

                self.assertEqual(result.code, "private_video")

    def test_no_attempt_that_explains_anything_yields_the_shared_fallback(self) -> None:
        self.assertEqual(
            fetch.classify_failures([failure("ERROR: connection reset")]).code,
            "media_fetch_failed",
        )


if __name__ == "__main__":
    unittest.main()
