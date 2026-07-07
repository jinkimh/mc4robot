from app.services.toolchain_probe import ProbeStatus, probe_python_import, probe_shell_command


def test_probe_python_import_reports_missing_module():
    result = probe_python_import("module_that_should_not_exist_mc4ros2")

    assert result.name == "module_that_should_not_exist_mc4ros2"
    assert result.status == ProbeStatus.FAIL
    assert "not importable" in result.message


def test_probe_shell_command_reports_available_command(monkeypatch):
    class Completed:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(*args, **kwargs):
        return Completed()

    monkeypatch.setattr("subprocess.run", fake_run)

    result = probe_shell_command("lttng", ["lttng", "--version"])

    assert result.name == "lttng"
    assert result.status == ProbeStatus.OK
    assert result.message == "available"
