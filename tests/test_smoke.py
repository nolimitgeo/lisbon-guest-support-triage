from airbnb_ai_agent_team import main


def test_package_runs(capsys):
    main()
    assert "airbnb-ai-agent-team" in capsys.readouterr().out
