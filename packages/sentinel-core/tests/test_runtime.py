from sentinel.runtime import detect_runtime


def test_runtime_detection():
    runtime = detect_runtime()

    assert runtime.architecture
    assert runtime.python_version
    assert runtime.operating_system


def test_termux_android_detection():
    runtime = detect_runtime()

    assert runtime.operating_system == "Android"
    assert runtime.runtime == "Termux"
