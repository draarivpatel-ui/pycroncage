"""Public API, immutable model, input coercion, policy, Quartz, reboot, and jitter tests."""
from __future__ import annotations

import array
import typing
import unittest
from datetime import datetime, timezone

import pycroncage
from helpers import CronCageTestCase
from pycroncage import (
    CI_POLICY,
    HIGH_FREQ_POLICY,
    SAAS_POLICY,
    STRICT_POLICY,
    CronCage,
    CronCageError,
    CronExpression,
    CronFinding,
    CronPolicy,
    FrequencyEstimate,
    audit_cron,
    create_cron_cage,
    estimate_frequency,
    get_policy,
    is_safe_cron,
    normalize_cron,
    parse_cron,
    suggest_jittered_cron,
    validate_cron,
)

START = datetime(2027, 1, 1, tzinfo=timezone.utc)


class PublicSurfaceTests(CronCageTestCase):
    def test_field_defaults_are_the_constructor_defaults(self):
        self.assertEqual(CronPolicy._field_defaults, CronPolicy()._asdict())
        self.assertEqual(CronFinding._field_defaults, {"field": None, "offset": None})

    def test_result_fields_have_types(self):
        for name in ("CronAuditResult", "CronExpression", "CronFinding", "CronPolicy", "FrequencyEstimate"):
            model = getattr(pycroncage, name)
            hints = typing.get_type_hints(model)
            for field in model._fields:
                self.assertIn(field, hints, name)
                self.assertIsNot(hints[field], typing.Any, name + "." + field)

    def test_version_constants(self):
        self.assertEqual(pycroncage.__version__, "1.2.1")
        self.assertEqual(pycroncage.PYCRONCAGE_VERSION, "1.2.1")

    def test_all_exports_exist(self):
        for name in pycroncage.__all__:
            self.assertTrue(hasattr(pycroncage, name), name)

    def test_error_codes_prefixed(self):
        for code in pycroncage.PYCRONCAGE_ERROR_CODES.values():
            self.assertTrue(code.startswith("PYCRONCAGE_"))

    def test_error_object_shape(self):
        error = CronCageError("PYCRONCAGE_INVALID_INPUT", "detail", field="minute", offset=3)
        self.assertEqual(error.code, "PYCRONCAGE_INVALID_INPUT")
        self.assertEqual(error.detail, "detail")
        self.assertEqual(error.field, "minute")
        self.assertEqual(error.offset, 3)
        self.assertEqual(error.as_dict()["field"], "minute")

    def test_facade(self):
        cage = CronCage(HIGH_FREQ_POLICY)
        self.assertEqual(cage.normalize("0 0 * * 7"), "0 0 * * 0")
        self.assertTrue(cage.is_safe("0 0 * * *", start=START))
        self.assertEqual(cage.frequency("0 0 * * *").min_interval_seconds, 86400)
        self.assertEqual(len(cage.next("0 0 * * *", count=1, start=START)), 1)
        self.assertTrue(cage.jitter("0 * * * *", "tenant").split(" ")[0].isdigit())

    def test_create_facade(self):
        cage = create_cron_cage("high_freq")
        self.assertIs(cage.policy, HIGH_FREQ_POLICY)

    def test_validate_returns_normalized(self):
        self.assertEqual(validate_cron("0 0 * * 7", policy=HIGH_FREQ_POLICY, start=START), "0 0 * * 0")

    def test_validate_raises_first_frequency_error(self):
        with self.assertRaises(CronCageError) as caught:
            validate_cron("* * * * *", policy=SAAS_POLICY, start=START)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_FREQUENCY_TOO_HIGH")

    def test_is_safe_true_with_warning_only(self):
        self.assertTrue(is_safe_cron("0 0 * * *", policy=HIGH_FREQ_POLICY, start=START))

    def test_is_safe_false_on_error(self):
        self.assertFalse(is_safe_cron("* * * * *", policy=SAAS_POLICY, start=START))

    def test_is_safe_false_on_parser_input(self):
        self.assertFalse(is_safe_cron("0 0 * * *\n0 0 * * *", policy=HIGH_FREQ_POLICY, start=START))

    def test_get_policy_names(self):
        self.assertIs(get_policy("strict"), STRICT_POLICY)
        self.assertIs(get_policy("saas"), SAAS_POLICY)
        self.assertIs(get_policy("ci"), CI_POLICY)
        self.assertIs(get_policy("high_freq"), HIGH_FREQ_POLICY)
        self.assertIs(get_policy("high-freq"), HIGH_FREQ_POLICY)

    def test_get_policy_rejects_unknown(self):
        with self.assertRaises(CronCageError) as caught:
            get_policy("nothing")
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_POLICY")


class InputCoercionTests(CronCageTestCase):
    def test_bytes_input(self):
        parsed = parse_cron(b"0 0 * * *", policy=HIGH_FREQ_POLICY)
        self.assertEqual(parsed.normalized, "0 0 * * *")

    def test_bytearray_input_is_copied_and_decoded(self):
        data = bytearray(b"0 0 * * *")
        parsed = parse_cron(data, policy=HIGH_FREQ_POLICY)
        data[:] = b"1 1 1 1 1"
        self.assertEqual(parsed.normalized, "0 0 * * *")

    def test_memoryview_input(self):
        parsed = parse_cron(memoryview(b"0 0 * * *"), policy=HIGH_FREQ_POLICY)
        self.assertEqual(parsed.normalized, "0 0 * * *")

    def test_strided_memoryview_rejected_before_copy(self):
        view = memoryview(bytearray(b"0123456789"))[::2]
        with self.assertRaises(CronCageError) as caught:
            parse_cron(view, policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_INPUT")

    def test_nonbyte_memoryview_rejected_before_copy(self):
        view = memoryview(array.array("H", [48, 32]))
        with self.assertRaises(CronCageError) as caught:
            parse_cron(view, policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_INPUT")

    def test_multidimensional_memoryview_rejected_before_copy(self):
        view = memoryview(b"1234").cast("B", shape=[2, 2])
        with self.assertRaises(CronCageError) as caught:
            parse_cron(view, policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_INPUT")

    def test_released_memoryview(self):
        view = memoryview(b"0 0 * * *")
        view.release()
        with self.assertRaises(CronCageError) as caught:
            parse_cron(view, policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INPUT_RELEASED")

    def test_invalid_utf8(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(b"0 0 * * \xff", policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_UTF8")

    def test_unpaired_surrogate(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 * * \ud800", policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_UNPAIRED_SURROGATE")

    def test_invalid_input_type(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(123, policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_INPUT")

    def test_memoryview_precopy_length_bound(self):
        policy = HIGH_FREQ_POLICY.replace(max_expression_length=32, max_field_length=16)
        view = memoryview(b"0" * 33)
        with self.assertRaises(CronCageError) as caught:
            parse_cron(view, policy=policy)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_EXPRESSION_TOO_LONG")

    def test_string_unicode_length_bound(self):
        policy = HIGH_FREQ_POLICY.replace(max_expression_length=16, max_field_length=8)
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 * * *" + "x" * 20, policy=policy)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_EXPRESSION_TOO_LONG")


class ImmutabilityTests(CronCageTestCase):
    def test_policy_object_setattr_fails(self):
        with self.assertRaises(AttributeError):
            object.__setattr__(STRICT_POLICY, "min_interval_seconds", 1)

    def test_policy_assignment_fails(self):
        with self.assertRaises(AttributeError):
            STRICT_POLICY.min_interval_seconds = 1

    def test_finding_object_setattr_fails(self):
        finding = CronFinding("warning", "PYCRONCAGE_THUNDERING_HERD", "message")
        with self.assertRaises(AttributeError):
            object.__setattr__(finding, "message", "changed")

    def test_expression_object_setattr_fails(self):
        parsed = parse_cron("0 0 * * *", policy=HIGH_FREQ_POLICY)
        with self.assertRaises(AttributeError):
            object.__setattr__(parsed, "normalized", "* * * * *")

    def test_frequency_object_setattr_fails(self):
        frequency = estimate_frequency("0 0 * * *", policy=HIGH_FREQ_POLICY)
        with self.assertRaises(AttributeError):
            object.__setattr__(frequency, "min_interval_seconds", 1)

    def test_audit_result_object_setattr_fails(self):
        result = audit_cron("0 0 * * *", policy=HIGH_FREQ_POLICY, start=START)
        with self.assertRaises(AttributeError):
            object.__setattr__(result, "valid", False)

    def test_no_instance_dictionary_on_public_objects(self):
        result = audit_cron("0 0 * * *", policy=HIGH_FREQ_POLICY, start=START)
        parsed = parse_cron("0 0 * * *", policy=HIGH_FREQ_POLICY)
        for obj in (STRICT_POLICY, result, result.frequency, parsed):
            self.assertFalse(hasattr(obj, "__dict__"))

    def test_expression_constructor_copies_lists(self):
        seconds = [0]
        minutes = [0]
        hours = [0]
        months = [1]
        dom = [1]
        dow = [0]
        nth = [(0, 1)]
        features = ["nth-dow"]
        expression = CronExpression(
            "x", "x", 5, False, None, False,
            seconds, minutes, hours, months,
            False, dom, False, False, [],
            False, dow, [], nth, features,
        )
        seconds[0] = 59
        minutes.append(1)
        nth[0] = (1, 1)
        features.append("x")
        self.assertEqual(expression.seconds, (0,))
        self.assertEqual(expression.minutes, (0,))
        self.assertEqual(expression.dow_nth_values, ((0, 1),))
        self.assertEqual(expression.quartz_features, ("nth-dow",))

    def test_audit_result_copies_findings_list(self):
        finding = CronFinding("info", "PYCRONCAGE_SECONDS_DIALECT", "message")
        findings = [finding]
        frequency = FrequencyEstimate(None, 0, 0, 0, 0, False)
        result = pycroncage.CronAuditResult("x", True, findings, frequency, "UTC", [])
        findings.clear()
        self.assertEqual(result.findings, (finding,))

    def test_policy_replace_validates(self):
        with self.assertRaises(CronCageError):
            STRICT_POLICY.replace(min_interval_seconds=0)

    def test_policy_private_replace_also_validates(self):
        with self.assertRaises(CronCageError):
            STRICT_POLICY._replace(min_interval_seconds=0)

    def test_policy_unknown_replace_field(self):
        with self.assertRaises(CronCageError):
            STRICT_POLICY.replace(not_a_field=True)

    def test_policy_bool_types_exact(self):
        with self.assertRaises(CronCageError):
            CronPolicy(allow_seconds=1)

    def test_policy_integer_types_exact(self):
        with self.assertRaises(CronCageError):
            CronPolicy(min_interval_seconds=True)

    def test_finding_validation(self):
        with self.assertRaises(CronCageError):
            CronFinding("bad", "PYCRONCAGE_INVALID_INPUT", "message")


class PolicyEnforcementTests(CronCageTestCase):
    def test_strict_blocks_every_minute(self):
        result = audit_cron("* * * * *", policy=STRICT_POLICY, start=START)
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_FREQUENCY_TOO_HIGH", [item.code for item in result.findings])

    def test_saas_blocks_every_minute(self):
        self.assertFalse(audit_cron("* * * * *", policy=SAAS_POLICY, start=START).valid)

    def test_saas_allows_five_minute_interval(self):
        self.assertTrue(audit_cron("*/5 * * * *", policy=SAAS_POLICY, start=START).valid)

    def test_strict_allows_fifteen_minute_interval(self):
        self.assertTrue(audit_cron("*/15 * * * *", policy=STRICT_POLICY, start=START).valid)

    def test_ci_blocks_more_than_hourly(self):
        self.assertFalse(audit_cron("0,30 * * * *", policy=CI_POLICY, start=START).valid)

    def test_burst_list_blocked(self):
        result = audit_cron("0,1,2,3,4,5 * * * *", policy=SAAS_POLICY, start=START)
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_FREQUENCY_TOO_HIGH", [item.code for item in result.findings])

    def test_step_one_burst_blocked(self):
        self.assertFalse(audit_cron("*/1 * * * *", policy=SAAS_POLICY, start=START).valid)

    def test_seconds_dialect_blocked_by_default(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 * * * * *", policy=SAAS_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_SECONDS_FORBIDDEN")

    def test_seconds_dialect_info_when_enabled(self):
        result = audit_cron("0 * * * * *", policy=HIGH_FREQ_POLICY, start=START)
        self.assertIn("PYCRONCAGE_SECONDS_DIALECT", [item.code for item in result.findings])

    def test_max_findings_zero_fail_closed(self):
        policy = SAAS_POLICY.replace(max_findings=0)
        with self.assertRaises(CronCageError) as caught:
            audit_cron("* * * * *", policy=policy, start=START)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_POLICY_FAIL_CLOSED")

    def test_max_findings_zero_clean_expression_passes(self):
        policy = SAAS_POLICY.replace(max_findings=0)
        result = audit_cron("*/5 * * * *", policy=policy, start=START)
        self.assertTrue(result.valid)
        self.assertEqual(result.findings, tuple())

    def test_findings_truncated_fail_closed(self):
        policy = SAAS_POLICY.replace(max_findings=2)
        result = audit_cron("* * * * *", policy=policy, start=START)
        self.assertFalse(result.valid)
        self.assertEqual(result.findings[-1].code, "PYCRONCAGE_FINDINGS_TRUNCATED")

    def test_max_findings_one_reports_truncation(self):
        policy = SAAS_POLICY.replace(max_findings=1)
        result = audit_cron("* * * * *", policy=policy, start=START)
        self.assertEqual(len(result.findings), 1)
        self.assertEqual(result.findings[0].code, "PYCRONCAGE_FINDINGS_TRUNCATED")


class QuartzAndRebootTests(CronCageTestCase):
    def test_question_mark_rejected_by_default(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 ? * *", policy=SAAS_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_QUARTZ_FORBIDDEN")

    def test_last_day_accepted_with_quartz(self):
        parsed = parse_cron("0 0 L * ?", policy=HIGH_FREQ_POLICY)
        self.assertTrue(parsed.dom_last)
        self.assertTrue(parsed.dow_any)

    def test_last_weekday_accepted_with_quartz(self):
        parsed = parse_cron("0 0 LW * ?", policy=HIGH_FREQ_POLICY)
        self.assertTrue(parsed.dom_last_weekday)

    def test_nearest_weekday_accepted_with_quartz(self):
        parsed = parse_cron("0 0 15W * ?", policy=HIGH_FREQ_POLICY)
        self.assertEqual(parsed.dom_nearest_weekdays, (15,))

    def test_last_dow_accepted_with_quartz(self):
        parsed = parse_cron("0 0 ? * 5L", policy=HIGH_FREQ_POLICY)
        self.assertEqual(parsed.dow_last_values, (5,))

    def test_nth_dow_accepted_with_quartz(self):
        parsed = parse_cron("0 0 ? * 5#3", policy=HIGH_FREQ_POLICY)
        self.assertEqual(parsed.dow_nth_values, ((5, 3),))

    def test_quartz_modifier_in_list_rejected(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 L,15 * ?", policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_FIELD")

    def test_quartz_audit_advisory(self):
        result = audit_cron("0 0 L * ?", policy=HIGH_FREQ_POLICY, start=START)
        self.assertIn("PYCRONCAGE_QUARTZ_DIALECT", [item.code for item in result.findings])

    def test_reboot_forbidden_by_default(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("@reboot", policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_REBOOT_FORBIDDEN")

    def test_reboot_explicitly_enabled(self):
        policy = HIGH_FREQ_POLICY.replace(allow_reboot=True)
        result = audit_cron("@reboot", policy=policy, start=START)
        self.assertTrue(result.valid)
        self.assertEqual(result.findings[0].code, "PYCRONCAGE_REBOOT_ALLOWED")

    def test_reboot_next_runs_unsupported(self):
        policy = HIGH_FREQ_POLICY.replace(allow_reboot=True)
        parsed = parse_cron("@reboot", policy=policy)
        with self.assertRaises(CronCageError) as caught:
            pycroncage.next_runs(parsed, policy=policy)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_UNSUPPORTED_SCHEDULE")


class JitterTests(CronCageTestCase):
    def test_jitter_deterministic(self):
        first = suggest_jittered_cron("0 * * * *", "tenant", policy=HIGH_FREQ_POLICY)
        second = suggest_jittered_cron("0 * * * *", "tenant", policy=HIGH_FREQ_POLICY)
        self.assertEqual(first, second)

    def test_jitter_seed_changes_output_for_fixture(self):
        one = suggest_jittered_cron("0 * * * *", "tenant-one", policy=HIGH_FREQ_POLICY)
        two = suggest_jittered_cron("0 * * * *", "tenant-two", policy=HIGH_FREQ_POLICY)
        self.assertNotEqual(one, two)

    def test_jitter_moves_off_top_of_hour(self):
        jittered = suggest_jittered_cron("0 * * * *", "tenant", policy=HIGH_FREQ_POLICY)
        minute = int(jittered.split(" ")[0])
        self.assertGreaterEqual(minute, 1)
        self.assertLessEqual(minute, 59)

    def test_jitter_midnight_preserves_hour(self):
        jittered = suggest_jittered_cron("0 0 * * *", "tenant", policy=HIGH_FREQ_POLICY)
        parts = jittered.split(" ")
        self.assertNotEqual(parts[0], "0")
        self.assertEqual(parts[1], "0")

    def test_jitter_non_matching_schedule_unchanged(self):
        self.assertEqual(suggest_jittered_cron("15 * * * *", "tenant", policy=HIGH_FREQ_POLICY), "15 * * * *")

    def test_jitter_result_reparses(self):
        jittered = suggest_jittered_cron("0 * * * *", "tenant", policy=HIGH_FREQ_POLICY)
        self.assertEqual(normalize_cron(jittered, policy=HIGH_FREQ_POLICY), jittered)

    def test_jitter_rejects_invalid_runaway_input(self):
        with self.assertRaises(CronCageError) as caught:
            suggest_jittered_cron("* * * * *", "tenant", policy=SAAS_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_FREQUENCY_TOO_HIGH")

    def test_jitter_rejects_input_it_cannot_make_policy_compliant(self):
        policy = CI_POLICY.replace(allow_seconds=True)
        with self.assertRaises(CronCageError) as caught:
            suggest_jittered_cron("0,30 0 * * * *", "tenant", policy=policy)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_FREQUENCY_TOO_HIGH")

    def test_jitter_output_passes_audit(self):
        jittered = suggest_jittered_cron("0 * * * *", "tenant", policy=HIGH_FREQ_POLICY)
        self.assertTrue(audit_cron(jittered, policy=HIGH_FREQ_POLICY, start=START).valid)

    def test_jitter_invalid_seed_type(self):
        with self.assertRaises(CronCageError) as caught:
            suggest_jittered_cron("0 * * * *", object(), policy=HIGH_FREQ_POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_SEED")

    def test_jitter_integer_seed(self):
        value = suggest_jittered_cron("0 * * * *", 123, policy=HIGH_FREQ_POLICY)
        self.assertTrue(value.split(" ")[0].isdigit())

    def test_jitter_memoryview_seed(self):
        value = suggest_jittered_cron("0 * * * *", memoryview(b"tenant"), policy=HIGH_FREQ_POLICY)
        self.assertTrue(value.split(" ")[0].isdigit())


class AdditionalHardeningTests(CronCageTestCase):
    def test_preparsed_seconds_expression_enforced_against_strict_policy(self):
        parsed = parse_cron("0 * * * * *", policy=HIGH_FREQ_POLICY)
        result = audit_cron(parsed, policy=SAAS_POLICY, start=START)
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_SECONDS_FORBIDDEN", [item.code for item in result.findings])

    def test_preparsed_quartz_expression_enforced_against_strict_policy(self):
        parsed = parse_cron("0 0 L * ?", policy=HIGH_FREQ_POLICY)
        result = audit_cron(parsed, policy=SAAS_POLICY, start=START)
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_QUARTZ_FORBIDDEN", [item.code for item in result.findings])

    def test_expression_replace_copies_mutable_input(self):
        parsed = parse_cron("0 0 * * *", policy=HIGH_FREQ_POLICY)
        changed = parsed._replace(seconds=[1, 2])
        self.assertEqual(changed.seconds, (1, 2))
        self.assertIsInstance(changed.seconds, tuple)

    def test_expression_rejects_duplicate_constructor_values(self):
        with self.assertRaises(CronCageError):
            CronExpression(
                "x", "x", 5, False, None, False,
                (0, 0), (0,), (0,), (1,),
                True, tuple(), False, False, tuple(),
                True, tuple(), tuple(), tuple(), tuple(),
            )

    def test_expression_rejects_unsorted_constructor_values(self):
        with self.assertRaises(CronCageError):
            CronExpression(
                "x", "x", 5, False, None, False,
                (0,), (2, 1), (0,), (1,),
                True, tuple(), False, False, tuple(),
                True, tuple(), tuple(), tuple(), tuple(),
            )

    def test_expression_rejects_control_in_normalized_text(self):
        with self.assertRaises(CronCageError):
            CronExpression(
                "x", "bad\n", 5, False, None, False,
                (0,), (0,), (0,), (1,),
                True, tuple(), False, False, tuple(),
                True, tuple(), tuple(), tuple(), tuple(),
            )

    def test_timezone_data_fallback_audit_uses_utc(self):
        import unittest.mock
        import zoneinfo
        with unittest.mock.patch.object(zoneinfo, "ZoneInfo", side_effect=KeyError("missing")):
            result = audit_cron("15 9 * * *", policy=HIGH_FREQ_POLICY, timezone="America/New_York", start=START)
        self.assertTrue(result.valid)
        self.assertEqual(result.timezone, "UTC")
        self.assertIn("PYCRONCAGE_TIMEZONE_UNAVAILABLE", [item.code for item in result.findings])

    def test_timezone_data_unavailable_direct_next_runs_raises(self):
        import unittest.mock
        import zoneinfo
        with unittest.mock.patch.object(zoneinfo, "ZoneInfo", side_effect=KeyError("missing")):
            with self.assertRaises(CronCageError) as caught:
                pycroncage.next_runs("15 9 * * *", 1, START, policy=HIGH_FREQ_POLICY, timezone="America/New_York")
        self.assertErrorCode(caught.exception, "PYCRONCAGE_TIMEZONE_UNAVAILABLE")
