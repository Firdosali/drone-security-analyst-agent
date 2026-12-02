from app.services.observations import (
    SimulatedObservationProvider,
    categorize_object,
    normalize_label,
)


def test_simulated_provider_is_deterministic(tmp_path) -> None:
    provider = SimulatedObservationProvider(restricted_zones=["main gate", "warehouse"])
    first = provider.analyze(tmp_path / "frame_000000.jpg", frame_number=3, timestamp_seconds=6.0)
    second = provider.analyze(tmp_path / "frame_000000.jpg", frame_number=3, timestamp_seconds=6.0)

    assert [o.object_type for o in first.observations] == [
        o.object_type for o in second.observations
    ]
    assert first == second


def test_simulated_observations_are_marked_and_have_no_invented_confidence(tmp_path) -> None:
    provider = SimulatedObservationProvider(restricted_zones=["main gate"])
    analysis = provider.analyze(tmp_path / "frame.jpg", frame_number=0, timestamp_seconds=0.0)

    assert analysis.provider == "simulated"
    assert analysis.observations
    for observation in analysis.observations:
        assert observation.provider == "simulated"
        assert observation.confidence is None
        assert observation.bbox is None
        assert observation.attributes["simulated"] is True


def test_simulated_provider_uses_configured_zone(tmp_path) -> None:
    provider = SimulatedObservationProvider(restricted_zones=["main gate"])
    analysis = provider.analyze(tmp_path / "frame.jpg", frame_number=0, timestamp_seconds=0.0)
    person = next(o for o in analysis.observations if o.object_type == "person")
    assert person.location_label == "main gate"


def test_simulated_provider_creates_person_streak(tmp_path) -> None:
    provider = SimulatedObservationProvider(restricted_zones=["main gate"])
    for frame_number in (0, 1, 2):
        analysis = provider.analyze(
            tmp_path / "frame.jpg", frame_number=frame_number, timestamp_seconds=frame_number * 2.0
        )
        assert any(o.object_type == "person" for o in analysis.observations)


def test_label_normalization_and_categories() -> None:
    assert normalize_label(" Pickup_Truck ") == "pickup truck"
    assert categorize_object("Person") == "person"
    assert categorize_object("SUV") == "car"
    assert categorize_object("motorbike") == "motorcycle"
    assert categorize_object("traffic light") == "other"
