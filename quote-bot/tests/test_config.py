from pathlib import Path

from quote_bot.config import SampleRules, load


def test_defaults_point_at_the_two_sheets():
    cfg = load({}, base_dir=Path("/tmp/qb"))
    assert cfg.results_sheet_id == "1GdKqleo-OyqMpST7Xdp5V0QKOocykxAHdxUXzpP0Th8"
    assert cfg.mls_sheet_id == "1xd4W9neLUHBHp1Jh7jX8zP4kf4ZJSSwF33I3Z7RFe7I"
    assert cfg.mls_tab == "📋 Lead Tracker"
    assert cfg.google_credentials == Path("/tmp/qb/secrets/google-service-account.json")
    assert cfg.chrome_profile_dir == Path("/tmp/qb/chrome-profile")
    assert cfg.cdp_url is None
    assert cfg.headless is False
    assert cfg.logs_dir == Path("/tmp/qb/logs")
    assert cfg.state_file == Path("/tmp/qb/state.json")
    assert cfg.run_timeout_s == 600
    assert cfg.telegram_bot_token is None


def test_env_overrides():
    cfg = load(
        {
            "QB_CDP_URL": "http://localhost:9222",
            "QB_HEADLESS": "true",
            "QB_TELEGRAM_BOT_TOKEN": "t",
            "QB_TELEGRAM_CHAT_ID": "c",
            "QB_GOOGLE_CREDENTIALS": "/abs/key.json",
        },
        base_dir=Path("/tmp/qb"),
    )
    assert cfg.cdp_url == "http://localhost:9222"
    assert cfg.headless is True
    assert cfg.telegram_bot_token == "t" and cfg.telegram_chat_id == "c"
    assert cfg.google_credentials == Path("/abs/key.json")


def test_sample_rules_match_the_brief():
    rules = SampleRules()
    assert rules.applicant_first_name("Pasco County") == "Pasco"
    assert rules.applicant_first_name("Pinellas") == "Pinellas"
    assert rules.applicant_last_name("AE") == "Quote AE"
    assert rules.applicant_last_name("AH") == "Quote AH"
    assert rules.applicant_last_name("X") == "Quote X"
    assert rules.email == "matt@browninsuranceservices.com"
    assert rules.phone == "7274755630"
    assert rules.producer_name == "Matthew Williams"
    assert rules.dwelling_limit == 250000
    assert rules.replacement_cost == 250000
    assert rules.contents_limit == 0
    assert rules.deductible == 10000
    assert rules.foundation == "Slab"
