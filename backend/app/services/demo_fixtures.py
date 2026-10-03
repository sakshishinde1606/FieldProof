"""Deterministic synthetic evidence profiles used by the local demo."""


def synthetic_parcel_archetype(parcel_number: int) -> str:
    bucket = (parcel_number - 1) % 10
    if bucket == 0:
        return "healthy_canopy_after_claimed_total_loss"
    if bucket == 1:
        return "observed_ndvi_drop"
    if bucket in {8, 9}:
        return "cloudy_or_missing_data"
    return "legitimate_weather_loss"


def synthetic_parcel_archetype_from_ref(parcel_ref: str) -> str:
    prefix = "SYNTH-P-"
    if not parcel_ref.startswith(prefix):
        raise ValueError(f"Not a seeded synthetic parcel reference: {parcel_ref}")
    try:
        parcel_number = int(parcel_ref[len(prefix) :])
    except ValueError as exc:
        raise ValueError(f"Invalid synthetic parcel reference: {parcel_ref}") from exc
    if parcel_number < 1 or parcel_number > 40:
        raise ValueError(f"Synthetic parcel reference is outside the seeded range: {parcel_ref}")
    return synthetic_parcel_archetype(parcel_number)
