import unittest
from types import SimpleNamespace
from pydantic import ValidationError
from demo_organizer_application_details import ApplicationDetails, InformationRequest, application_state

class OrganizerApplicationDetailsTests(unittest.TestCase):
    def valid(self, **overrides):
        data=dict(project_name="Example project",organizer_type="artist",description="We plan to organize local concerts.",city="Praha",ticket_type="both",truthful=True)
        data.update(overrides)
        return ApplicationDetails(**data)
    def test_optional_website_no_business_id(self):
        self.assertEqual(self.valid().website,"")
        self.assertNotIn("ico",self.valid().model_dump())
    def test_invalid_inputs(self):
        for values in ({"website":"javascript:alert(1)"},{"website":"https://user:pass@example.com"},{"truthful":False},{"description":" "},{"organizer_type":"admin"}):
            with self.subTest(values=values),self.assertRaises(ValidationError):
                self.valid(**values)
    def test_legacy_not_backfilled(self):
        row=SimpleNamespace(status="pending",details_json=None,requested_fields_json=None)
        self.assertEqual(application_state(row),dict(status="pending",legacy=True,details=None,requested_fields=[]))
    def test_no_arbitrary_requested_fields(self):
        with self.assertRaises(ValidationError):
            InformationRequest(fields=["password"])
