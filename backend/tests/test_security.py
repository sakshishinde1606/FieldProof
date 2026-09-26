from app.core.security import create_access_token, decode_access_token, hash_password, verify_password


def test_password_hash_verifies_only_matching_password() -> None:
    encoded = hash_password("synthetic-demo-password")

    assert encoded != "synthetic-demo-password"
    assert verify_password("synthetic-demo-password", encoded)
    assert not verify_password("wrong-password", encoded)


def test_access_token_carries_subject_and_role() -> None:
    token = create_access_token("user-123", "analyst")

    assert decode_access_token(token)["sub"] == "user-123"
    assert decode_access_token(token)["role"] == "analyst"
