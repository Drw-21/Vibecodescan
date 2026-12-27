import uuid

from tests.client import PASSWORD, last_email_token


def test_uganda_defaults(business):
    settings = business.get("/settings")
    assert (settings["currency"], settings["timezone"], settings["country"]) == (
        "UGX",
        "Africa/Kampala",
        "UG",
    )
    assert settings["tax_registered"] is False


def test_settings_changes_are_saved_and_audited(business):
    business.patch("/settings", {"name": "Kira Pharmacy", "cashier_discount_limit": "0.1"})
    assert business.get("/settings")["name"] == "Kira Pharmacy"
    entry = business.get("/audit-log")["items"][0]
    assert entry["action"] == "organization.updated"
    assert entry["details"]["changes"]["name"] == "Kira Pharmacy"


def test_required_settings_cannot_be_blanked_and_unknown_ones_are_refused(business):
    business.patch("/settings", {"name": None}, expect=422)
    business.patch("/settings", {"currency": "USD"}, expect=422)
    business.patch("/settings", {"timezone": "Mars/Olympus"}, expect=422)


def test_one_person_can_run_several_businesses(business):
    second = business.api.post("/organizations", {"name": "Second Shop"})
    names = {item["name"] for item in business.api.get("/auth/me")["organizations"]}
    assert names == {"Test Shop", "Second Shop"}
    assert business.api.get(f"/organizations/{second['id']}/settings")["name"] == "Second Shop"


def test_branch_codes_are_unique_within_a_business_only(business, new_business):
    business.post("/branches", {"name": "Ntinda", "code": "NTD"})
    business.post("/branches", {"name": "Other", "code": "NTD"}, expect=409)
    new_business().post("/branches", {"name": "Ntinda", "code": "NTD"})


def test_staff_are_limited_to_their_branches(business):
    other = business.post("/branches", {"name": "Ntinda", "code": "NTD"})
    cashier = business.staff("Cashier", branch_ids=[other["id"]])
    assert [item["id"] for item in cashier.get("/branches")] == [other["id"]]


def test_a_cashier_cannot_manage_the_business(business):
    cashier = business.staff("Cashier")
    cashier.get("/settings")
    cashier.patch("/settings", {"name": "Mine now"}, expect=403)
    cashier.get("/members", expect=403)
    cashier.get("/audit-log", expect=403)
    cashier.post("/branches", {"name": "X", "code": "XX"}, expect=403)


def test_invitation_works_once_and_can_be_revoked(business, new_api):
    address = f"new-{uuid.uuid4().hex[:10]}@example.com"
    invitation = {
        "email": address,
        "role_id": business.role_id("Cashier"),
        "branch_access": {"all_branches": True},
    }
    first = business.post("/invitations", invitation)
    token = last_email_token(address)
    preview = new_api().post("/auth/invitation/preview", {"token": token}, expect=200)
    assert preview == {
        "organization_name": "Test Shop",
        "email": address,
        "has_account": False,
    }
    business.api.request("DELETE", f"{business.path}/invitations/{first['id']}", expect=204)
    accept = {"token": token, "full_name": "New", "password": PASSWORD}
    new_api().post("/auth/invitation/accept", accept, expect=400)

    business.post("/invitations", invitation)
    accept["token"] = last_email_token(address)
    new_api().post("/auth/invitation/accept", accept, expect=200)
    new_api().post("/auth/invitation/accept", accept, expect=400)


def test_someone_else_cannot_accept_an_invitation_for_an_existing_account(business, new_api):
    address = f"known-{uuid.uuid4().hex[:10]}@example.com"
    invited = new_api()
    invited.register(address, "Known")
    business.post(
        "/invitations",
        {
            "email": address,
            "role_id": business.role_id("Manager"),
            "branch_access": {"all_branches": True},
        },
    )
    accept = {"token": last_email_token(address), "full_name": "X", "password": PASSWORD}
    stranger = new_api()
    stranger.register(f"stranger-{uuid.uuid4().hex[:10]}@example.com", "S")
    assert stranger.post("/auth/invitation/accept", accept, expect=403)["code"] == "sign_in_first"
    new_api().post("/auth/invitation/accept", accept, expect=403)
    assert invited.post("/auth/invitation/accept", accept, expect=200)["organizations"]


def test_removed_staff_lose_access_at_once(business):
    cashier = business.staff("Cashier")
    membership_id = cashier.get("/me")["membership_id"]
    business.patch(f"/members/{membership_id}", {"is_active": False})
    cashier.get("/settings", expect=404)


def test_the_last_owner_cannot_be_removed(business):
    me = business.get("/me")["membership_id"]
    problem = business.patch(f"/members/{me}", {"is_active": False}, expect=422)
    assert problem["code"] == "last_owner"
    business.patch(f"/members/{me}", {"role_ids": [business.role_id("Cashier")]}, expect=422)


def test_staff_managers_cannot_give_themselves_more_power(business):
    role = business.post("/roles", {"name": "HR", "permissions": ["members.manage"]})
    helper = business.staff("Cashier")
    helper_id = helper.get("/me")["membership_id"]
    business.patch(f"/members/{helper_id}", {"role_ids": [role["id"]]})
    owner_role = business.role_id("Owner")
    helper.patch(f"/members/{helper_id}", {"role_ids": [owner_role]}, expect=403)
    helper.post("/roles", {"name": "Boss", "permissions": ["accounting.post"]}, expect=403)
    owner_id = business.get("/me")["membership_id"]
    helper.patch(f"/members/{owner_id}", {"is_active": False}, expect=403)


def test_built_in_roles_cannot_be_changed(business):
    role_id = business.role_id("Cashier")
    business.api.request(
        "PUT",
        f"{business.path}/roles/{role_id}",
        json={"name": "Cashier", "permissions": []},
        expect=422,
    )


def test_till_codes(business):
    device = business.post(
        "/devices", {"branch_id": business.branch["id"], "name": "Front", "code": "T01"}
    )
    assert device["is_active"]
    business.post(
        "/devices", {"branch_id": business.branch["id"], "name": "Back", "code": "T01"}, expect=409
    )
