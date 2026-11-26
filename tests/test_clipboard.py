import os
import subprocess

import clipboard_utils


def test_path_with_quote_and_brackets_is_passed_literally(tmp_path, monkeypatch):
    folder = tmp_path / "D'Amico [voice]"
    folder.mkdir()
    clip = folder / "Recording.mp3"
    clip.write_bytes(b"x")
    calls = []

    def fake_run(cmd, env=None, **kwargs):
        calls.append((cmd, env))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(clipboard_utils.subprocess, "run", fake_run)
    ok, _ = clipboard_utils.copy_file_to_clipboard(str(clip))
    assert ok
    cmd, env = calls[0]
    assert "-LiteralPath" in cmd[-1]
    assert str(clip) not in cmd[-1], "the path must not be part of the command text"
    assert env["QAR_CLIPBOARD_PATH"] == os.path.abspath(str(clip))
