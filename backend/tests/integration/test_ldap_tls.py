def test_ldap_login_requires_a_trusted_directory_certificate(
    client, configure, ldap_encrypted_directory
):
    configure(auth_mode="ldap")
    for name, value in ldap_encrypted_directory.items():
        configure(**{name.lower(): value})
    credentials = {"username": "alice", "password": "correct horse"}
    trusted = client.post("/api/v2/login", json=credentials)
    assert trusted.status_code == 200, trusted.text
    assert "grocy_session" in trusted.cookies
    assert client.get("/api/user").json()[0]["username"] == "alice"

    configure(ldap_ca_certs_file=None)
    untrusted = client.post("/api/v2/login", json=credentials)
    assert untrusted.status_code == 401, untrusted.text
    assert "grocy_session" not in untrusted.cookies
