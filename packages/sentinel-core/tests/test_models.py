from sentinel.domain.models import (
    Agent,
    Artifact,
    Device,
    Event,
    Memory,
    Mission,
    Session,
    Task,
)


def test_device_model():
    device = Device(
        name="Fold 5",
        platform="Android",
        architecture="aarch64",
        runtime="Termux",
    )

    assert device.id.startswith("device_")
    assert device.status == "online"


def test_agent_model():
    agent = Agent(
        name="test-agent",
        provider="local",
        model="test-model",
    )

    assert agent.id.startswith("agent_")
    assert agent.status == "offline"


def test_mission_model():
    mission = Mission(
        name="Bootstrap",
        objective="Initialize SENTINEL.",
    )

    assert mission.status == "draft"


def test_task_model():
    task = Task(
        mission_id="mission_test",
        name="Initialize",
        instruction="Initialize the node.",
    )

    assert task.status == "pending"


def test_session_model():
    session = Session(
        task_id="task_test",
        agent_id="agent_test",
    )

    assert session.status == "active"


def test_event_model():
    event = Event(
        event_type="test.created",
        source="test",
    )

    assert event.id.startswith("event_")


def test_memory_model():
    memory = Memory(
        content="SENTINEL test memory",
        memory_type="episodic",
    )

    assert memory.content == "SENTINEL test memory"


def test_artifact_model():
    artifact = Artifact(
        name="test.txt",
        artifact_type="text",
        location="/tmp/test.txt",
    )

    assert artifact.id.startswith("artifact_")
