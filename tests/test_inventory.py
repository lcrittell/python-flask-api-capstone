def test_environment_crud(client, auth, admin_auth, environment):
    resp = client.post("/environment", json={"name": "staging"}, headers=auth)
    assert resp.status_code == 409

    resp = client.get(f"/environment/{environment['id']}", headers=auth)
    assert resp.status_code == 200
    assert resp.get_json()["region"] == "eu-west-1"

    # Only admins can delete.
    assert client.delete(f"/environment/{environment['id']}", headers=auth).status_code == 403
    assert client.delete(f"/environment/{environment['id']}", headers=admin_auth).status_code == 200
    assert client.get(f"/environment/{environment['id']}", headers=auth).status_code == 404


def test_asset_create_validates_input(client, auth, environment):
    resp = client.post(
        "/asset",
        json={"hostname": "bad", "ip_address": "999.1.1.1", "port": 70000, "environment_id": environment["id"]},
        headers=auth,
    )
    assert resp.status_code == 422
    errors = resp.get_json()["errors"]["json"]
    assert "ip_address" in errors and "port" in errors


def test_asset_create_unknown_environment(client, auth):
    resp = client.post(
        "/asset", json={"hostname": "h", "ip_address": "10.0.0.1", "environment_id": 999}, headers=auth
    )
    assert resp.status_code == 404


def test_asset_lifecycle(client, auth, admin_auth, asset, environment):
    assert asset["status"] == "unknown"
    assert asset["environment"]["name"] == "staging"

    # Duplicate hostname
    resp = client.post(
        "/asset",
        json={"hostname": asset["hostname"], "ip_address": "10.1.0.6", "environment_id": environment["id"]},
        headers=auth,
    )
    assert resp.status_code == 409

    # Partial update only touches the fields sent
    resp = client.put(f"/asset/{asset['id']}", json={"os": "rhel-9"}, headers=auth)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["os"] == "rhel-9" and body["ip_address"] == "10.1.0.5"

    # Filtering
    assert len(client.get("/asset?status=unknown", headers=auth).get_json()) == 1
    assert client.get("/asset?status=healthy", headers=auth).get_json() == []
    assert len(client.get(f"/asset?hostname={asset['hostname']}", headers=auth).get_json()) == 1

    assert client.delete(f"/asset/{asset['id']}", headers=auth).status_code == 403
    assert client.delete(f"/asset/{asset['id']}", headers=admin_auth).status_code == 200


def test_labels(client, auth, admin_auth, asset, environment):
    env_id = environment["id"]
    resp = client.post(f"/environment/{env_id}/label", json={"name": "pci"}, headers=auth)
    assert resp.status_code == 201
    label = resp.get_json()

    assert client.post(f"/environment/{env_id}/label", json={"name": "pci"}, headers=auth).status_code == 409

    resp = client.post(f"/asset/{asset['id']}/label/{label['id']}", headers=auth)
    assert resp.status_code == 201
    got = client.get(f"/asset/{asset['id']}", headers=auth).get_json()
    assert [lbl["name"] for lbl in got["labels"]] == ["pci"]

    # Cannot delete a label still in use
    assert client.delete(f"/label/{label['id']}", headers=admin_auth).status_code == 400

    resp = client.delete(f"/asset/{asset['id']}/label/{label['id']}", headers=auth)
    assert resp.status_code == 200
    assert client.delete(f"/label/{label['id']}", headers=admin_auth).status_code == 202


def test_label_must_match_asset_environment(client, auth, asset):
    other = client.post("/environment", json={"name": "prod"}, headers=auth).get_json()
    label = client.post(f"/environment/{other['id']}/label", json={"name": "web"}, headers=auth).get_json()
    resp = client.post(f"/asset/{asset['id']}/label/{label['id']}", headers=auth)
    assert resp.status_code == 400
