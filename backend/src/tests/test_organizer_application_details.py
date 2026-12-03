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
        self.assertEqual(application_state(row),dict(status="pending",legacy=True,details=None,requested_fields=[],decision=None,second_review_pending=False,revision=None))
    def test_no_arbitrary_requested_fields(self):
        with self.assertRaises(ValidationError):
            InformationRequest(fields=["password"])


    def test_decision_validation_and_distinct_borderline_review(self):
        import json
        from demo_organizer_application_details import OrganizerDecision, decision_snapshot, review_transition
        base=dict(approve=True,format_category="community",reason="Independent community meeting",revision="123",language="en")
        for patch in ({"format_category":"excluded"},{"approve":False},{"approve":"true"},{"reason":"short"}):
            with self.subTest(patch=patch),self.assertRaises(ValidationError):
                OrganizerDecision(**(base|patch))
        rejected=OrganizerDecision(**(base|{"approve":False,"format_category":"excluded","reason_code":"format"}))
        self.assertEqual(rejected.reason_code,"format")
        proposal=OrganizerDecision(**(base|{"format_category":"borderline"}))
        row=SimpleNamespace(pending_review_json=None)
        self.assertTrue(review_transition(row,proposal,1))
        row.pending_review_json=json.dumps({"reviewer_id":1,"decision":decision_snapshot(proposal)})
        with self.assertRaisesRegex(ValueError,"independent_reviewer_required"):
            review_transition(row,proposal,1)
        self.assertFalse(review_transition(row,proposal,2))
        with self.assertRaisesRegex(ValueError,"borderline_review_changed"):
            review_transition(row,OrganizerDecision(**(base|{"format_category":"borderline","reason":"Different stated facts"})),2)
